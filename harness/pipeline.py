"""Orders, from submit_order to a live version: discovery, build, gate, deploy, release; and change
orders, built and switched in while the old version keeps serving."""
import asyncio
import json
import logging
import os
import re
import time
from pathlib import Path

from .build import Product, examine, failure_feedback, gate, implement, plan_issues
from .discovery import ROUND1, ROUND2, Discovery
from .ledger import ledger_row
from .llm import MODELS, chat
from .mcpc import McpClient, ToolError
from .runtime import Runtime
from .store import ROOT, Store
from .worldproxy import WorldProxy

log = logging.getLogger("pipeline")
RELEASES = ROOT / "releases.jsonl"

SAMPLE_SYSTEM = """You choose read-only tool calls that show the data shapes an app will handle. From the
brief and the tool list, pick up to 8 calls of read tools (get, find, search, list, read) with arguments
that exist in the brief (ids, emails, order numbers) or are likely to exist. Never pick a tool that
changes anything. Return JSON {"calls": [{"tool": str, "args": {}}]}."""


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "product").lower()).strip("-")[:40] or "product"


class Pipeline:
    def __init__(self, store: Store, runtime: Runtime):
        self.store, self.runtime = store, runtime
        self.tasks: dict[str, asyncio.Task] = {}
        self.products: dict[str, Product] = {}
        self.locks: dict[str, asyncio.Lock] = {}

    def models_in_use(self):
        return sorted({MODELS["planner"], MODELS["examiner"], MODELS["app"],
                       MODELS["builder_cheap"].split("/", 1)[1], MODELS["builder_strong"].split("/", 1)[1]})

    def new_product_id(self, a: dict) -> str:
        return f"{slug(a.get('client_name') or 'client')}-{slug(a.get('order_id', ''))[:8]}"

    def resolve_product(self, product_id: str | None, run_id: str | None) -> str:
        if product_id and (self.store.product(product_id) or product_id in self.runtime.live):
            return product_id
        if run_id:
            row = self.store.one("select product_id from products where run_id=? order by rowid desc", run_id)
            if row:
                return row["product_id"]
        return product_id or ""

    def resume(self):
        """After a restart, continue every order that was not finished."""
        for row in self.store.q("select order_id from orders where state not in ('live', 'failed')"):
            log.info("resuming order %s", row["order_id"])
            self.start(row["order_id"])

    def start(self, order_id: str):
        if order_id not in self.tasks or self.tasks[order_id].done():
            self.tasks[order_id] = asyncio.create_task(self._run(order_id))

    def _status(self, order_id, state, stage="", note=""):
        self.store.set_order(order_id, state=state, stage=stage, note=note[:900])
        log.info("order %s: %s / %s %s", order_id, state, stage, note[:200])

    async def _run(self, order_id: str):
        o = self.store.order(order_id)
        if not str(json.loads(o["world"] or "{}").get("mcp_url", "")).startswith("https://"):
            self._status(order_id, "failed", "no world", "the order has no world address to build against")
            return
        try:
            if o["kind"] == "change":
                await self.change(o)
            else:
                await self.new_product(o)
        except Exception as e:
            log.exception("order %s failed", order_id)
            self._status(order_id, "failed", "error", f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------------ helpers
    def _world(self, o) -> McpClient:
        w = json.loads(o["world"] or "{}")
        return McpClient(w["mcp_url"], w["factory_token"], timeout=60)

    def _app_env(self, o) -> dict:
        w = json.loads(o["world"] or "{}")
        env = {"WORLD_MCP_URL": w.get("mcp_url", ""), "APP_TOKEN": w.get("app_token", ""),
               "OPENROUTER_API_KEY": os.environ["OPENROUTER_API_KEY"], "MODEL_NAME": MODELS["app"]}
        gw = json.loads(o["model_gateway"] or "null")
        if isinstance(gw, dict):
            base = gw.get("openai_base_url") or gw.get("OPENAI_BASE_URL") or (gw.get("addresses") or {}).get("openai")
            key = gw.get("api_key") or gw.get("key")
            if base and key:
                env.update({"MODEL_OPENAI_BASE_URL": base, "MODEL_API_KEY": key,
                            "MODEL_NAME": gw.get("model") or (gw.get("models") or ["gpt-4o-mini"])[0]})
        return env

    async def _samples(self, world: McpClient, ctx: dict, p: Product, order_id: str) -> dict:
        reads = [t for t in ctx["tools"] if re.search(r"(get|find|search|list|read|returns)", t["name"])
                 and t["name"] not in ("view",)]
        plan = await chat([{"role": "system", "content": SAMPLE_SYSTEM},
                           {"role": "user", "content": json.dumps({"view": ctx.get("view"), "tools": reads})[:20000]}],
                          model=MODELS["planner"], product_id=p.id, stage="discovery:samples", order_id=order_id,
                          run_id=p.run_id, max_tokens=2000)
        out = {}
        for c in (plan.get("calls") or [])[:8]:
            if c.get("tool") not in {t["name"] for t in reads}:
                continue
            try:
                out[f"{c['tool']}__{len(out)}"] = {"args": c.get("args"), "result": await world.call(c["tool"], c.get("args") or {})}
            except ToolError as e:
                out[f"{c['tool']}__{len(out)}"] = {"args": c.get("args"), "error": e.message[:500]}
        return out

    async def _build_and_gate(self, p: Product, o: dict, mold: dict, issues: list, world: McpClient,
                              version: str, change_text: str = "", first_model: str | None = None) -> tuple[str, dict]:
        """Implement and examine in parallel, then gate; on failure, feed back what must hold and try
        again, stepping up the builder model on the last attempt. Returns (commit, gate record)."""
        order_id = o["order_id"]
        proxy = WorldProxy(world)
        proxy_url = await proxy.start()
        try:
            try:
                await world.call("practice_reset")
            except ToolError:
                pass
            plan = [first_model or MODELS["builder_cheap"], MODELS["builder_cheap"], MODELS["builder_strong"]]
            self._status(order_id, "building", "implement+examine", f"builder {plan[0]}")
            impl, _cov = await asyncio.gather(
                implement(p, issues, order_id, plan[0], proxy_url, change_text=change_text),
                examine(p, mold, order_id, change_text=change_text, virtual_now=o.get("virtual_now", "")))
            record, sha = {}, ""
            for attempt in range(len(plan)):
                sha = p.commit(f"Build state after attempt {attempt + 1} (run {p.run_id}, order {order_id})")
                self._status(order_id, "testing", f"gate attempt {attempt + 1}", f"commit {sha[:8]}")
                record = await gate(p, p.export(f"{version}-rc{attempt + 1}", sha), version, order_id)
                if record["pass"]:
                    break
                if attempt + 1 >= len(plan):
                    break
                model = plan[attempt + 1]
                ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="route",
                           outcome=f"gate failed {record['passed']}/{record['total']}; next builder {model}",
                           model=model, reason="step up after repeated gate failure" if model == MODELS["builder_strong"]
                           else "retry on the same tier with the failing rules")
                self._status(order_id, "building", f"fix attempt {attempt + 2}", f"{len(record['failed'])} checks failing; builder {model}")
                await implement(p, issues, order_id, model, proxy_url, feedback=failure_feedback(p, record),
                                change_text=change_text, effort="high" if model == MODELS["builder_strong"] else "medium")
            return sha, record
        finally:
            await proxy.stop()

    async def _deploy(self, p: Product, o: dict, version: str, sha: str) -> None:
        self._status(o["order_id"], "deploying", "start", version)
        path = p.export(version, sha)
        v = await self.runtime.start(p.id, version, path, self._app_env(o))
        if not await self.runtime.healthy(v):
            raise RuntimeError(f"version {version} did not become healthy")
        await self.runtime.switch(p.id, version)
        self.store.x("update releases set commit_sha=?, order_id=?, run_id=? where product_id=? and version=?",
                     sha, o["order_id"], o["run_id"], p.id, version)

    def _release_row(self, p: Product, o: dict, version: str, sha: str, gate_record: dict, kind: str):
        row = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "product_id": p.id, "version": version,
               "commit": sha, "repo": p.gh[1] if p.gh else str(p.repo), "run_id": o["run_id"], "order_id": o["order_id"],
               "kind": kind, "gate": f"{gate_record.get('passed')}/{gate_record.get('total')}",
               "gate_pass": gate_record.get("pass"), "virtual_now": o.get("virtual_now")}
        with open(RELEASES, "a") as f:
            f.write(json.dumps(row) + "\n")

    # ------------------------------------------------------------------ new product
    async def new_product(self, o: dict):
        order_id, run_id = o["order_id"], o["run_id"]
        pid = o["product_id"]
        p = Product(pid, run_id)
        self.products[pid] = p
        world = self._world(o)
        cp_path = p.dir / "checkpoint.json"
        cp = json.loads(cp_path.read_text()) if cp_path.exists() else {}

        def save():
            p.dir.mkdir(parents=True, exist_ok=True)
            cp_path.write_text(json.dumps(cp, indent=1))

        if not self.store.product(pid):
            self.store.put_product(pid, run_id=run_id, order_id=order_id, data={"client": o["client_name"]})
        if "mold" not in cp:  # discovery runs once per order; a restart resumes after it
            self._status(order_id, "discovering", "context")
            disc = Discovery(world, o, pid, run_id)
            ctx = await disc.gather_context()
            samples = await self._samples(world, ctx, p, order_id)
            cp.update(ctx=ctx, samples=samples)
            save()
            self._status(order_id, "discovering", "interview round 1")
            await disc.interview(ctx, 1, ROUND1)
            self._status(order_id, "discovering", "interview round 2")
            await disc.interview(ctx, 2, ROUND2)
            self._status(order_id, "discovering", "mold")
            mold = await disc.write_mold(ctx)
            mold["version"] = "1.0.0"
            cp["mold"] = mold
            save()
        ctx, samples, mold = cp["ctx"], cp["samples"], cp["mold"]
        self.store.put_product(pid, data={"client": o["client_name"], "mold": mold})

        if "issues" not in cp:
            self._status(order_id, "building", "repository")
            p.init_repo(mold, ctx["tools"], samples)
            await p.ensure_github(f"{o['client_name']}: built by abdi-delivery-harness from order {order_id}")
            if p.gh:
                cp["gh"] = list(p.gh)
                self.store.put_product(pid, repo=p.gh[1], data={"client": o["client_name"], "mold": mold, "gh": list(p.gh)})
            n = await p.issue("Mold 1.0.0 from discovery", f"Order {order_id}, run {run_id}.\n\nThe mold is in `mold/MOLD.md`. "
                              f"Discovery log: conversations/{pid}/{order_id}.jsonl in the harness repository.")
            p.commit(f"Mold 1.0.0 from discovery (run {run_id}, order {order_id}, stage discovery)\n\nRefs #{n}")
            planned = await plan_issues(p, mold, order_id)
            issues = [(await p.issue(i["title"], i["body"] + f"\n\nRules: {', '.join(i.get('rules', []))}"), i) for i in planned]
            p.commit(f"Plan: issues {' '.join(f'#{n}' for n, _ in issues)} (run {run_id}, order {order_id}, stage plan)")
            cp["issues"] = issues
            save()
        issues = [tuple(x) for x in cp["issues"]]
        if cp.get("gh"):
            p.gh = tuple(cp["gh"])

        sha, record = await self._build_and_gate(p, o, mold, issues, world, "1.0.0")
        if not record.get("pass"):
            ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="gate-override",
                       outcome=f"released with {len(record.get('failed', []))} failing checks after all attempts",
                       commit=sha)
        await self._deploy(p, o, "1.0.0", sha)
        release = {"product_id": pid, "version": "1.0.0", "commit_sha": sha,
                   "notes": f"gate {record.get('passed')}/{record.get('total')}" + ("" if record.get("pass") else " (override)")}
        if p.gh:
            release["repo_url"] = p.gh[1]
        r = await world.call("mark_build_complete", {"order_id": order_id, "release": release})
        self._release_row(p, o, "1.0.0", sha, record, "new_product")
        self.store.set_order(order_id, release="1.0.0")
        self._status(order_id, "live", "released", json.dumps(r)[:300])

    # ------------------------------------------------------------------ change order
    async def change(self, o: dict):
        order_id, run_id = o["order_id"], o["run_id"]
        pid = self.resolve_product(o["product_id"], run_id)
        self.store.set_order(order_id, product_id=pid)
        prod = self.store.product(pid)
        if not prod:
            raise RuntimeError(f"unknown product {pid}")
        p = self.products.get(pid)
        if not p:  # after a harness restart: the repository is on disk
            p = self.products[pid] = Product(pid, prod["run_id"])
            if prod["data"].get("gh"):
                p.gh = tuple(prod["data"]["gh"])
        world = self._world(o)
        lock = self.locks.setdefault(pid, asyncio.Lock())
        async with lock:
            current = prod["data"].get("mold") or {}
            major, minor, _ = (current.get("version") or "1.0.0").split(".")
            version = f"{major}.{int(minor) + 1}.0"
            self._status(order_id, "discovering", "change questions")
            disc = Discovery(world, o, pid, run_id)
            ctx = {"request": o["request_text"], "client": o["client_name"], "view": None, "policies": [],
                   "tools": [{"name": t.name, "description": t.description} for t in await world.list_tools()]}
            await disc.interview(ctx, 3, 3, extra=(
                f"\n\nThis is a CHANGE ORDER at virtual time {o['virtual_now']}:\n{o['request_text']}\n"
                f"Current rules:\n{json.dumps(current.get('rules', []))[:12000]}\n"
                "Ask only what you must to apply it exactly (effective time, edges). Zero questions is fine."))
            mold = await disc.write_mold(ctx, previous=current, change_text=f"(virtual time {o['virtual_now']}) {o['request_text']}")
            mold["version"] = version
            mold.setdefault("decisions", []).append({"decision": f"Change order {order_id} applies from virtual time {o['virtual_now']}",
                                                     "reason": o["request_text"][:300]})
            p.write_mold(mold)
            n = await p.issue(f"Change order: {o['request_text'][:80]}", f"Order {order_id} at virtual time {o['virtual_now']}.\n\n{o['request_text']}")
            p.commit(f"Mold {version} for change order (run {run_id}, order {order_id}, stage discovery)\n\nRefs #{n}")
            issue = {"title": "Apply the change order", "body": o["request_text"], "rules": []}
            sha, record = await self._build_and_gate(p, o, mold, [(n, issue)], world, version, change_text=o["request_text"],
                                                     first_model=MODELS["builder_strong"])
            if not record.get("pass"):
                ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="gate-override",
                           outcome=f"change released with {len(record.get('failed', []))} failing checks", commit=sha)
            await self._deploy(p, o, version, sha)
            r = await world.call("report_change_live", {"order_id": order_id, "version": version, "commit_sha": sha})
            prod["data"]["mold"] = mold
            self.store.put_product(pid, data=prod["data"])
            self._release_row(p, o, version, sha, record, "change")
            self.store.set_order(order_id, release=version)
            self._status(order_id, "live", "change live", json.dumps(r)[:300])
