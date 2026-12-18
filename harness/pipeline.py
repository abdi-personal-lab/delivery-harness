"""Orders, from submit_order to a live version: discovery, build, gate, deploy, release; and change
orders, built and switched in while the old version keeps serving."""
import asyncio
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path

from . import claude_code
from .build import CHECKS, LESSONS, Product, examine, failure_feedback, gate, implement, git, plan_issues, review_checks
from .discovery import CONFIRM_EXTRA, CONV, ROUND1, ROUND2, ROUND3, Discovery, patch_mold
from .ledger import ledger_row
from .llm import BACKEND, MODELS, chat
from .mcpc import McpClient, ToolError
from .runtime import Runtime
from .store import ROOT, Store, raw
from .worldproxy import WorldProxy

log = logging.getLogger("pipeline")
RELEASES = ROOT / "releases.jsonl"
SHAPES = ROOT / "harness" / "shapes.json"   # recorded tool answers with their values replaced
NO_LLM = os.environ.get("NO_LLM") == "1"     # spend nothing: release what an identical earlier order already built
KILL = ROOT / "state" / "KILL"              # create this file to stop all building
CHANGE_LIMIT_S = int(os.environ.get("CHANGE_LIMIT_S", "900"))
ORDER_BUDGET_USD = float(os.environ.get("ORDER_BUDGET_USD", "8" if BACKEND == "claude-code" else "2.5"))
MIN_START_USD = float(os.environ.get("MIN_START_USD", "3.0"))   # a first build and one change order, with a reserve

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
        self.holding: set[str] = set()   # products with a change order in progress
        self.answered: dict[str, list] = {}
        self.on_release = None           # set by the front door: delivers what was held

    def models_in_use(self):
        return sorted({m.removeprefix("openrouter/") for m in MODELS.values()})

    def new_product_id(self, a: dict) -> str:
        return f"{slug(a.get('client_name') or 'client')}-{slug(a.get('run_id') or a.get('order_id', ''))[-8:]}"

    def resolve_product(self, product_id: str | None, run_id: str | None) -> str:
        if product_id and (self.store.product(product_id) or product_id in self.runtime.live):
            return product_id
        if run_id:
            row = self.store.one("select product_id from products where run_id=? order by rowid desc", run_id)
            if row:
                return row["product_id"]
        return product_id or ""

    async def restore_live(self):
        """After a restart, start again the version each product was serving, so a shift keeps its app."""
        for row in self.store.q("select product_id, live_version, order_id from products where live_version is not null"):
            o = self.store.order(row["order_id"] or "")
            if not o or time.time() - (o["updated"] or 0) > 6 * 3600:
                continue
            path = ROOT / "work" / "products" / row["product_id"] / "releases" / row["live_version"]
            if not path.exists():
                continue
            self.runtime.stop_leftover(path, row["live_version"])
            v = await self.runtime.start(row["product_id"], row["live_version"], path, self._app_env(o))
            if await self.runtime.healthy(v):
                await self.runtime.switch(row["product_id"], row["live_version"])
                log.info("restored %s %s", row["product_id"], row["live_version"])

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
        if BACKEND == "claude-code" and not NO_LLM:
            gw = await claude_code.gateway(MODELS["app"].split("/", 1)[1])
            gw.labels = {"product_id": o["product_id"] or "", "run_id": o["run_id"] or "", "order_id": order_id}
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
    def spent(self, order_id: str) -> float:
        total = 0.0
        for f in (ROOT / "ledger").glob("*.jsonl"):
            for line in f.read_text().splitlines():
                row = json.loads(line)
                if row.get("order_id") == order_id and row.get("run_id") == (self.store.order(order_id) or {}).get("run_id"):
                    total += row.get("api_cost_usd") or row.get("cost_usd") or 0
        return total

    def guard(self, order_id: str):
        if KILL.exists():
            raise RuntimeError("stopped by the kill switch (state/KILL)")

    def earlier_release(self, client: str, pid: str) -> tuple[Path, str] | None:
        """The last first-version release the harness made for the same client (not one built under a change order)."""
        if not RELEASES.exists():
            return None
        rows = [json.loads(l) for l in RELEASES.read_text().splitlines()]
        for r in reversed(rows):
            repo = ROOT / "work" / "products" / r["product_id"] / "repo"
            if r["kind"] == "new_product" and r["product_id"] != pid and r["product_id"].startswith(slug(client) + "-") and repo.exists():
                return repo, r["commit"]
        return None

    def _world(self, o) -> McpClient:
        w = json.loads(o["world"] or "{}")
        return McpClient(w["mcp_url"], w["factory_token"], timeout=60)

    def _app_env(self, o) -> dict:
        w = json.loads(o["world"] or "{}")
        env = {"WORLD_MCP_URL": w.get("mcp_url", ""), "APP_TOKEN": w.get("app_token", ""),
               "OPENROUTER_API_KEY": "none" if NO_LLM else os.environ["OPENROUTER_API_KEY"], "MODEL_NAME": MODELS["app"]}
        if claude_code.GATEWAY and not NO_LLM:
            env.update(claude_code.GATEWAY.env())
        gw = json.loads(o["model_gateway"] or "null")
        if isinstance(gw, dict):
            base = gw.get("openai_base_url") or gw.get("OPENAI_BASE_URL") or (gw.get("addresses") or {}).get("openai")
            key = gw.get("api_key") or gw.get("key")
            if base and key:
                env.update({"MODEL_OPENAI_BASE_URL": base, "MODEL_API_KEY": key,
                            "MODEL_NAME": gw.get("model") or (gw.get("models") or ["gpt-4o-mini"])[0]})
        return env

    def repeat_of(self, o: dict) -> dict | None:
        """The last order from the same client with the same request, when its mold, code and checks are all on disk."""
        if os.environ.get("REUSE", "1") != "1" or not RELEASES.exists():
            return None
        for r in reversed([json.loads(l) for l in RELEASES.read_text().splitlines()]):
            pdir = ROOT / "work" / "products" / r["product_id"]
            old = self.store.order(r["order_id"])
            if (r["kind"] == "new_product" and r["product_id"] != o["product_id"] and old
                    and old["client_name"] == o["client_name"] and old["request_text"].strip() == o["request_text"].strip()
                    and (pdir / "checkpoint.json").exists() and (CHECKS / r["product_id"]).exists()):
                return {"row": r, "cp": json.loads((pdir / "checkpoint.json").read_text()), "repo": pdir / "repo"}
        return None

    async def _repeat_order(self, p: Product, o: dict, world: McpClient, old: dict) -> tuple[str, dict, dict] | None:
        """The same order again: ask the same questions, and when every number in the answers is unchanged, start from
        the earlier mold, code and checks and only apply the lessons since. None means: treat it as a new order."""
        order_id, run_id, row = o["order_id"], o["run_id"], old["row"]
        self._status(order_id, "discovering", "same order as before: asking the same questions")
        disc = Discovery(world, o, p.id, run_id)
        log_path = CONV / row["product_id"] / f"{row['order_id']}.jsonl"
        before = [r for r in map(json.loads, log_path.read_text().splitlines()) if r.get("kind") == "qa"]
        sem = asyncio.Semaphore(4)

        async def again(q):
            async with sem:
                return await disc.ask(q["persona_id"], q["question"], q["why"], q["round"])
        await asyncio.gather(*(again(q) for q in before))

        def numbers(qa):
            return {n for q in qa for n in re.findall(r"\d+(?:\.\d+)?", q.get("answer", ""))}
        missing, new = numbers(before) - numbers(disc.qa), numbers(disc.qa) - numbers(before)
        ledger_row(product_id=p.id, run_id=run_id, order_id=order_id, stage="repeat-order", commit=row["commit"],
                   outcome=f"{len(disc.qa)} questions asked again; numbers gone {sorted(missing)[:8]}, new {sorted(new)[:8]}")
        if NO_LLM:
            if missing or new:
                raise RuntimeError("the client's answers changed and NO_LLM is set: this order needs a real build")
            p.init_from(old["repo"], row["commit"])
            git(p.repo, "reset", "-q", "--hard", row["commit"])
            mold = old["cp"]["mold"]
            self.store.put_product(p.id, data={"client": o["client_name"], "mold": mold, "repeats": row["product_id"]})
            done, total = (int(n) for n in row["gate"].split("/"))
            return row["commit"], {"pass": row["gate_pass"], "passed": done, "total": total, "failed": [""] * (total - done)}, mold
        if missing or new:
            self.answered[order_id] = disc.qa  # the question cap is spent: the new build uses these answers
            return None
        p.init_from(old["repo"], row["commit"])
        names = {t["name"] for t in old["cp"]["ctx"]["tools"]}
        known = json.loads(SHAPES.read_text()) if SHAPES.exists() else {}
        samples = {**old["cp"]["samples"], **{f"{k}__recorded": v for k, v in known.items() if k in names}}
        shapes_changed = samples != old["cp"]["samples"]
        ledger_row(product_id=p.id, run_id=run_id, order_id=order_id, stage="repeat-order", commit=row["commit"],
                   outcome="recorded data shapes changed since the last build: the examiner writes new checks" if shapes_changed
                   else "same data shapes: the earlier checks are kept")
        changes = {re.sub(r"[^a-z0-9]+", "_", r["order_id"].lower())
                   for r in self.store.q("select order_id from orders where product_id=? and kind='change'", row["product_id"])}
        if not shapes_changed:  # checks written against guessed shapes would fail a correct app
            shutil.copytree(CHECKS / row["product_id"], p.checks, dirs_exist_ok=True,
                            ignore=lambda d, names: [n for n in names if any(f"test_change_{c}_" in n for c in changes)])
        (p.checks / "OBSOLETE.json").unlink(missing_ok=True)
        shutil.rmtree(p.checks / "gate", ignore_errors=True)
        note = "Not a new policy. These lessons correct how the rules were read in an earlier build:\n\n" + LESSONS
        mold = await patch_mold(disc, old["cp"]["mold"], note, o["virtual_now"])
        mold["version"] = "1.0.0"
        p.write_mold(mold, old["cp"]["ctx"]["tools"], samples)
        await p.ensure_github(f"{o['client_name']}: built by abdi-delivery-harness from order {order_id}")
        n = await p.issue("Correct what the last shift got wrong", f"Order {order_id} repeats {row['order_id']}; started from release {row['commit'][:12]}.\n\n{LESSONS}")
        p.commit(f"Mold 1.0.0 for a repeated order (run {run_id}, order {order_id}, stage discovery)\n\nRefs #{n}")
        self.store.put_product(p.id, data={"client": o["client_name"], "mold": mold, **({"gh": list(p.gh)} if p.gh else {})})
        issue = {"title": "Correct what the last shift got wrong", "body": LESSONS, "rules": []}
        sha, record = await self._build_and_gate(p, o, mold, [(n, issue)], world, "1.0.0", change_text=note, fresh=False,
                                                 new_checks=shapes_changed)
        return sha, record, mold

    def _built_change(self, p: Product, o: dict, earlier: str) -> str:
        """The commit an earlier run built for a change order with the same text."""
        same = [r["order_id"] for r in self.store.q("select order_id, request_text from orders where product_id=? and kind='change'", earlier)
                if (r["request_text"] or "").strip() == o["request_text"].strip()]
        for old_id in same:
            sha = git(ROOT / "work" / "products" / earlier / "repo", "log", "-1", "--format=%H", "--fixed-strings", f"--grep=order {old_id}, stage implement")
            if sha:
                git(p.repo, "fetch", "-q", str(ROOT / "work" / "products" / earlier / "repo"), sha, check=False)
                return sha
        raise RuntimeError("no earlier build of this change order, and NO_LLM is set")

    async def _report_live(self, world: McpClient, order_id: str, version: str, sha: str):
        for attempt in range(4):
            try:
                return await world.call("report_change_live", {"order_id": raw(order_id), "version": version, "commit_sha": sha})
            except ToolError as e:
                if "run_ended" in str(e) or attempt == 3:
                    raise
                await asyncio.sleep(2 * (attempt + 1))

    async def _samples(self, world: McpClient, ctx: dict, p: Product, order_id: str) -> dict:
        reads = [t for t in ctx["tools"] if re.search(r"(get|find|search|list|read|returns)", t["name"])
                 and t["name"] not in ("view",)]
        plan = await chat([{"role": "system", "content": SAMPLE_SYSTEM},
                           {"role": "user", "content": json.dumps({"view": ctx.get("view"), "tools": reads})[:20000]}],
                          model=MODELS["planner"], product_id=p.id, stage="discovery:samples", order_id=order_id,
                          run_id=p.run_id, max_tokens=2000)
        # Shapes recorded from the real services in earlier runs, for the tools this world has.
        names = {t["name"] for t in ctx["tools"]}
        known = json.loads(SHAPES.read_text()) if SHAPES.exists() else {}
        out = {f"{k}__recorded": v for k, v in known.items() if k in names}
        for c in (plan.get("calls") or [])[:8]:
            if c.get("tool") not in {t["name"] for t in reads}:
                continue
            try:
                out[f"{c['tool']}__{len(out)}"] = {"args": c.get("args"), "result": await world.call(c["tool"], c.get("args") or {})}
            except ToolError as e:
                out[f"{c['tool']}__{len(out)}"] = {"args": c.get("args"), "error": e.message[:500]}
        return out

    async def _examine(self, p: Product, mold: dict, order_id: str, change_text: str, virtual_now: str):
        """Two tries. A change can still go out on the product's existing checks; a first version cannot."""
        for attempt in (1, 2):
            try:
                return await examine(p, mold, order_id, change_text=change_text, virtual_now=virtual_now)
            except Exception as e:
                log.exception("examiner attempt %d failed", attempt)
                ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="examine", outcome=f"attempt {attempt} failed: {e}"[:200])
                if attempt == 2 and not change_text:
                    raise

    async def _build_and_gate(self, p: Product, o: dict, mold: dict, issues: list, world: McpClient,
                              version: str, change_text: str = "", fresh: bool = True, new_checks: bool = False) -> tuple[str, dict]:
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
            # Routing, from attempt 1's ledger: the cheap builder took 43 min for 23/26 checks; the strong one fixed
            # the rest in 5 min. A build that blocks a live shift goes to the strong model only.
            plan = [MODELS["builder_strong"]] * (2 if change_text else 3)
            self.guard(order_id)
            self._status(order_id, "building", "implement+examine", f"builder {plan[0]}")
            impl, _cov = await asyncio.gather(
                implement(p, issues, order_id, plan[0], proxy_url, change_text=change_text, fresh=fresh),
                self._examine(p, mold, order_id, "" if new_checks else change_text, o.get("virtual_now", "")))
            record, sha = {}, ""
            for attempt in range(len(plan)):
                sha = p.commit(f"Build state after attempt {attempt + 1} (run {p.run_id}, order {order_id})")
                self._status(order_id, "testing", f"gate attempt {attempt + 1}", f"commit {sha[:8]}")
                record = await gate(p, p.export(f"{version}-rc{attempt + 1}", sha), version, order_id)
                if record["pass"]:
                    break
                self.guard(order_id)
                # A wrong check would send the builder after something it can never satisfy.
                self._status(order_id, "testing", "examiner reviews failing checks", f"{len(record['failed'])} failing")
                try:
                    corrected = await review_checks(p, mold, record, order_id)
                except Exception as e:  # the review is a help, never a reason to lose a version that is ready
                    log.exception("check review failed")
                    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="review-checks", outcome=f"failed: {e}"[:200])
                    corrected = 0
                if corrected:
                    record = await gate(p, p.export(f"{version}-rc{attempt + 1}b", sha), version, order_id)
                    if record["pass"]:
                        break
                if attempt + 1 >= len(plan):
                    break
                if self.spent(order_id) >= ORDER_BUDGET_USD:
                    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="budget",
                               outcome=f"order budget ${ORDER_BUDGET_USD} reached; no further attempt")
                    break
                model = plan[attempt + 1]
                ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="route",
                           outcome=f"gate failed {record['passed']}/{record['total']}; next builder {model}",
                           model=model, reason="retry on the same tier with the failing rules")
                self._status(order_id, "building", f"fix attempt {attempt + 2}", f"{len(record['failed'])} checks failing; builder {model}")
                await implement(p, issues, order_id, model, proxy_url, feedback=failure_feedback(p, record),
                                change_text=change_text, fresh=False)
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
        old = None if cp else self.repeat_of(o)
        if old:
            done = await self._repeat_order(p, o, world, old)
            if done:
                await self._release_first(p, o, world, done[0], done[1])
                return
        if NO_LLM:
            raise RuntimeError("no identical earlier order to repeat, and NO_LLM is set")
        if "mold" not in cp:  # discovery runs once per order; a restart resumes after it
            self._status(order_id, "discovering", "context")
            disc = Discovery(world, o, pid, run_id)
            ctx = await disc.gather_context()
            samples = await self._samples(world, ctx, p, order_id)
            cp.update(ctx=ctx, samples=samples)
            save()
            if order_id in self.answered:
                disc.qa = self.answered[order_id]
            else:
                self._status(order_id, "discovering", "interview round 1")
                await disc.interview(ctx, 1, ROUND1)
                self._status(order_id, "discovering", "interview round 2")
                await disc.interview(ctx, 2, ROUND2)
                self._status(order_id, "discovering", "confirmation round")
                await disc.interview(ctx, 3, ROUND3, extra=CONFIRM_EXTRA)
            self._status(order_id, "discovering", "mold")
            mold = await disc.write_mold(ctx)
            mold["version"] = "1.0.0"
            cp["mold"] = mold
            save()
        ctx, samples, mold = cp["ctx"], cp["samples"], cp["mold"]
        self.store.put_product(pid, data={"client": o["client_name"], "mold": mold})

        if "issues" not in cp:
            self._status(order_id, "building", "repository")
            base = self.earlier_release(o["client_name"], pid)
            if base and not p.repo.exists():
                p.init_from(*base)
                cp["base"] = base[1]
                ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="base", outcome=f"started from own release {base[1][:12]}", commit=base[1])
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

        sha, record = await self._build_and_gate(p, o, mold, issues, world, "1.0.0", fresh="base" not in cp)
        await self._release_first(p, o, world, sha, record)

    async def _release_first(self, p: Product, o: dict, world: McpClient, sha: str, record: dict):
        pid, order_id, run_id = p.id, o["order_id"], o["run_id"]
        if not record.get("pass"):
            ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="gate-override",
                       outcome=f"released with {len(record.get('failed', []))} failing checks after all attempts",
                       commit=sha)
        await self._deploy(p, o, "1.0.0", sha)
        release = {"product_id": pid, "version": "1.0.0", "commit_sha": sha,
                   "notes": f"gate {record.get('passed')}/{record.get('total')}" + ("" if record.get("pass") else " (override)")}
        if p.gh:
            release["repo_url"] = p.gh[1]
        r = await world.call("mark_build_complete", {"order_id": raw(order_id), "release": release})
        self._release_row(p, o, "1.0.0", sha, record, "new_product")
        self.store.set_order(order_id, release="1.0.0")
        self._status(order_id, "live", "released", json.dumps(r)[:300])

    # ------------------------------------------------------------------ change order
    async def change(self, o: dict):
        pid = self.resolve_product(o["product_id"], o["run_id"])
        try:
            # New work is held while the change is built; past the limit it goes to whatever version is live.
            async with asyncio.timeout(CHANGE_LIMIT_S):
                try:
                    await self._change(o)
                except TimeoutError:
                    raise
                except Exception as e:
                    if "run_ended" in str(e) or self.store.order(o["order_id"])["release"]:
                        raise  # the run is over, or the change is already live: nothing to build again
                    log.exception("change %s: first try failed; trying once more", o["order_id"])
                    await self._change(o)
        finally:
            self.holding.discard(pid)
            if self.on_release:
                await self.on_release(pid)

    async def _change(self, o: dict):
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
            if NO_LLM:
                sha = self._built_change(p, o, prod["data"].get("repeats", ""))
                await self._deploy(p, o, version, sha)
                r = await world.call("report_change_live", {"order_id": raw(order_id), "version": version, "commit_sha": sha})
                ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="repeat-change", commit=sha, outcome="released the version built for the same change order earlier")
                self._release_row(p, o, version, sha, {}, "change")
                self.store.set_order(order_id, release=version)
                self._status(order_id, "live", "change live", json.dumps(r)[:300])
                return
            self._status(order_id, "discovering", "change questions")
            disc = Discovery(world, o, pid, run_id)
            mold = await patch_mold(disc, current, o["request_text"], o["virtual_now"])
            mold["version"] = version
            mold.setdefault("decisions", []).append({"decision": f"Change order {order_id} applies from virtual time {o['virtual_now']}",
                                                     "reason": o["request_text"][:300]})
            p.write_mold(mold)
            n = await p.issue(f"Change order: {o['request_text'][:80]}", f"Order {order_id} at virtual time {o['virtual_now']}.\n\n{o['request_text']}")
            p.commit(f"Mold {version} for change order (run {run_id}, order {order_id}, stage discovery)\n\nRefs #{n}")
            issue = {"title": "Apply the change order", "body": o["request_text"], "rules": []}
            sha, record = await self._build_and_gate(p, o, mold, [(n, issue)], world, version, change_text=o["request_text"], fresh=False)
            if not record.get("pass"):
                ledger_row(product_id=pid, run_id=run_id, order_id=order_id, stage="gate-override",
                           outcome=f"change released with {len(record.get('failed', []))} failing checks", commit=sha)
            await self._deploy(p, o, version, sha)
            self.store.set_order(order_id, release=version)  # live from here on, whatever the report does
            r = await self._report_live(world, order_id, version, sha)
            prod["data"]["mold"] = mold
            self.store.put_product(pid, data=prod["data"])
            self._release_row(p, o, version, sha, record, "change")
            self.store.set_order(order_id, release=version)
            self._status(order_id, "live", "change live", json.dumps(r)[:300])
