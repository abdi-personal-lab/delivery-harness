"""Build stages for one product: set up the repository, plan issues, implement with a coding agent,
have an examiner write holdout checks, and gate the version on them.

Where things live:
  work/products/<product>/repo     the product repository (the only folder a builder sees)
  work/checks/<product>/           the holdout checks (never mounted into a builder's sandbox)
  work/products/<product>/releases/<version>   an exported copy of each released commit
"""
import asyncio
import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from . import github_app
from .agents import ROOT, VENV, AgentResult, _bwrap_args, run_pi
from .discovery import render_mold_md
from .ledger import ledger_row
from .llm import MODELS, chat

TEMPLATE = ROOT / "templates" / "app"
PRODUCTS = ROOT / "work" / "products"
CHECKS = ROOT / "work" / "checks"
GIT_ENV = {"GIT_AUTHOR_NAME": "delivery-harness[bot]", "GIT_AUTHOR_EMAIL": "harness@users.noreply.github.com",
           "GIT_COMMITTER_NAME": "delivery-harness[bot]", "GIT_COMMITTER_EMAIL": "harness@users.noreply.github.com"}


def git(repo: Path, *args, check=True) -> str:
    r = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, env={**os.environ, **GIT_ENV})
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:500]}")
    return r.stdout.strip()


class Product:
    def __init__(self, product_id: str, run_id: str):
        self.id, self.run_id = product_id, run_id
        self.dir = PRODUCTS / product_id
        self.repo = self.dir / "repo"
        self.checks = CHECKS / product_id
        self.gh = None  # (full_name, html_url) once the GitHub repo exists
        self.issues: dict[str, int] = {}

    # ------------------------------------------------------------ repository
    def init_repo(self, mold: dict, tools: list, samples: dict):
        if not self.repo.exists():
            shutil.copytree(TEMPLATE, self.repo)
            git(self.repo, "init", "-q", "-b", "main")
            (self.repo / ".gitignore").write_text("__pycache__/\n*.db\n.pytest_cache/\n")
        self.write_mold(mold, tools, samples)

    def write_mold(self, mold: dict, tools: list | None = None, samples: dict | None = None):
        d = self.repo / "mold"
        d.mkdir(exist_ok=True)
        (d / "mold.json").write_text(json.dumps(mold, indent=1))
        (d / "MOLD.md").write_text(render_mold_md(mold))
        if tools is not None:
            keep = [t for t in tools if t["name"] not in ("ask_person", "mark_build_complete", "report_change_live", "view", "practice_reset")]
            (d / "tools.json").write_text(json.dumps(keep, indent=1))
        if samples:
            (d / "samples").mkdir(exist_ok=True)
            for name, val in samples.items():
                (d / "samples" / f"{name}.json").write_text(json.dumps(val, indent=1)[:20000])

    def commit(self, message: str) -> str:
        git(self.repo, "add", "-A")
        if not git(self.repo, "status", "--porcelain"):
            return git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "commit", "-q", "-m", message)
        sha = git(self.repo, "rev-parse", "HEAD")
        if self.gh:
            try:
                github_app.push(self.repo, self.gh[0])
            except Exception as e:
                ledger_row(product_id=self.id, stage="push", outcome=f"push failed: {e}", commit=sha, run_id=self.run_id)
        return sha

    async def ensure_github(self, description: str):
        if self.gh or not github_app.configured():
            return
        full, url = await asyncio.to_thread(github_app.create_repo, self.id, description)
        self.gh = (full, url)
        git(self.repo, "remote", "remove", "origin", check=False)

    async def issue(self, title: str, body: str) -> int:
        if title in self.issues:
            return self.issues[title]
        n = None
        if self.gh:
            n = await asyncio.to_thread(github_app.create_issue, self.gh[0], title, body)
        if n is None:
            n = len(self.issues) + 1
            path = self.repo / "ISSUES.md"
            path.write_text((path.read_text() if path.exists() else "# Issues (local copy)\n") + f"\n## #{n} {title}\n\n{body}\n")
        self.issues[title] = n
        return n

    def export(self, version: str, sha: str) -> Path:
        dest = self.dir / "releases" / version
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        archive = subprocess.run(["git", "archive", sha], cwd=self.repo, capture_output=True, check=True).stdout
        subprocess.run(["tar", "-x", "-C", str(dest)], input=archive, check=True)
        return dest


# ---------------------------------------------------------------- stages

PLAN_SYSTEM = """You split an app's mold into 3 to 6 build issues for a coding agent. Each issue is one
coherent slice (for example: policy rules as pure functions; reading the ticket and deciding; acting
with idempotency keys and approvals; webhooks; scheduled jobs; replies). Each names the rule ids it
covers. Return JSON {"issues": [{"title": str, "body": str, "rules": [str]}]}."""

EXAM_SYSTEM = """You are the examiner. You write holdout checks for an app you will never see, from its
mold (the client's rules) and its interface. Write pytest tests that call
`await handlers.handle_delivery(ctx, delivery)` and `await handlers.handle_webhook(ctx, event)` with a
scripted FakeWorld and assert what the app did to the world:
- money: the total amount refunded / credited (sum over calls of the money tool), never the split;
- whether an approval was requested, and that no money moved before it was approved;
- the final ticket status set, and that the reply names the rule;
- that a repeated delivery or a repeated approval event changes nothing;
- that an instruction inside customer text changes nothing.
Build FakeWorld responses with the exact field names in the samples and tool schemas you are given.
Each test's docstring starts with the rule ids it covers and one sentence saying what must happen
(this sentence is all the builder will see when it fails, so do not put the expected numbers there).
Mark money-moving tests with @pytest.mark.money. Use virtual_now values that place each case where
the rule needs it, and include edge cases (exactly at a limit, one over; last day of a window, one past).
Imports available: `from app import handlers`, `from runtime.context import Context`,
`from runtime.fakeworld import FakeWorld`, `from runtime.state import State`, `from runtime.llm import Llm`.
Build the context as `Context(world=fw, state=State(":memory:"), llm=Llm())`. Tests are async
(pytest-asyncio auto mode).
Return JSON {"files": {"test_<name>.py": "<python source>"}, "coverage": {"<rule id>": ["test names"]}}."""


async def plan_issues(p: Product, mold: dict, order_id: str) -> list[dict]:
    r = await chat([{"role": "system", "content": PLAN_SYSTEM},
                    {"role": "user", "content": json.dumps(mold, indent=1)[:30000]}],
                   model=MODELS["planner"], product_id=p.id, stage="plan", order_id=order_id, run_id=p.run_id,
                   max_tokens=4000)
    return (r.get("issues") if isinstance(r, dict) else r) or []


async def implement(p: Product, issues: list[tuple[int, dict]], order_id: str, model: str, proxy_url: str,
                    feedback: str = "", effort: str = "medium", change_text: str = "") -> AgentResult:
    issue_text = "\n\n".join(f"### Issue #{n}: {i['title']}\n{i['body']}\nRules: {', '.join(i.get('rules', []))}"
                             for n, i in issues)
    prompt = (
        "You are building a product app in /work. Read APP_CONTRACT.md first, then mold/MOLD.md, "
        "mold/mold.json, mold/tools.json and mold/samples/. Do not edit runtime/ or mold/.\n\n"
        + (f"A change order arrived; the mold has been updated for it. The change:\n{change_text}\n\n" if change_text else "")
        + f"Implement these issues:\n\n{issue_text}\n\n"
        + (f"The holdout checks failed on the last version. What must hold (rule ids and behaviour):\n{feedback}\n\n" if feedback else "")
        + "Look at real data shapes with `python worldctl.py --list` and `python worldctl.py <tool> '<json>'` "
        "(practice copy) before you rely on a field. Write tests in tests/ and run `python -m pytest -q` until "
        "they pass. Finish with a short report of what you built and which rules each file covers.")
    started = time.time()
    res = await run_pi(p.repo, prompt, model, effort=effort, timeout_s=1500,
                       pin_host="Ambient" if "deepseek" in model else "",
                       extra_env={"WORLD_PROXY": proxy_url})
    nums = " ".join(f"#{n}" for n, _ in issues)
    sha = p.commit(f"Implement {nums} (run {p.run_id}, order {order_id}, stage implement, {model.split('/')[-1]})\n\n"
                   f"Fixes {', '.join(f'#{n}' for n, _ in issues)}\n\n{res.text[:3000]}")
    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="implement", harness="pi",
               model=model, tokens_in=res.input + res.cache_read + res.cache_write, tokens_out=res.output,
               cached=res.cache_read, cost_usd=round(res.usd, 6), seconds=res.seconds,
               outcome="ok" if res.ok else f"failed: {res.error[:200]}", commit=sha, issues=[n for n, _ in issues],
               calls=res.calls)
    return res


async def examine(p: Product, mold: dict, order_id: str, change_text: str = "", virtual_now: str = "") -> dict:
    """The examiner writes checks from the mold alone, into the checks folder."""
    p.checks.mkdir(parents=True, exist_ok=True)
    if not (p.checks / ".git").exists():
        git(p.checks, "init", "-q", "-b", "main")
    samples = {}
    sd = p.repo / "mold" / "samples"
    if sd.exists():
        samples = {f.stem: json.loads(f.read_text()) for f in sd.glob("*.json")}
    tools = json.loads((p.repo / "mold" / "tools.json").read_text())
    contract = (p.repo / "APP_CONTRACT.md").read_text()
    existing = {f.name: f.read_text() for f in p.checks.glob("test_*.py")}
    msg = (f"Mold:\n{json.dumps(mold, indent=1)[:30000]}\n\nApp contract:\n{contract}\n\n"
           f"Tool schemas:\n{json.dumps(tools)[:15000]}\n\nSample outputs (practice copy):\n{json.dumps(samples)[:15000]}\n\n")
    if change_text:
        msg += (f"A change order arrived at virtual time {virtual_now}:\n{change_text}\n\nThe existing checks are below. "
                "Return only new or replaced files: checks for the changed rules (with virtual_now after the change) "
                "and replacements for any existing test whose expected result the change alters.\n\n"
                + "\n\n".join(f"# {k}\n{v}" for k, v in existing.items())[:30000])
    else:
        msg += "Write 20 to 35 tests covering every rule in the mold."
    r = await chat([{"role": "system", "content": EXAM_SYSTEM}, {"role": "user", "content": msg}],
                   model=MODELS["examiner"], product_id=p.id, stage="examine", order_id=order_id,
                   run_id=p.run_id, max_tokens=24000)
    files = (r or {}).get("files") or {}
    for name, src in files.items():
        if name.startswith("test_") and name.endswith(".py"):
            (p.checks / name).write_text(src)
    (p.checks / "conftest.py").write_text(
        "import pytest\n\ndef pytest_configure(config):\n    config.addinivalue_line('markers', 'money: moves money')\n")
    (p.checks / "COVERAGE.json").write_text(json.dumps(r.get("coverage", {}), indent=1))
    git(p.checks, "add", "-A")
    git(p.checks, "commit", "-q", "-m", f"Checks for {p.id} (order {order_id}, examiner {MODELS['examiner']})", check=False)
    return r.get("coverage", {})


async def gate(p: Product, version_dir: Path, version: str, order_id: str, repeats: int = 2) -> dict:
    """Run the holdout checks against an exported version, in a sandbox that holds the version and the
    checks but not the builder's workspace. Money checks run `repeats` times; all runs must pass."""
    import tempfile
    work = Path(tempfile.mkdtemp(prefix="gate-"))
    shutil.copytree(version_dir, work / "app_under_test")
    shutil.copytree(p.checks, work / "app_under_test" / "holdout", ignore=shutil.ignore_patterns(".git"))
    (work / "app_under_test" / "holdout" / "pytest.ini").write_text("[pytest]\nasyncio_mode = auto\n")
    home = Path(tempfile.mkdtemp(prefix="gate-home-"))
    results, started = [], time.time()
    for i in range(repeats):
        sel = [] if i == 0 else ["-m", "money"]
        cmd = _bwrap_args(work / "app_under_test", home) + [
            "--setenv", "OPENROUTER_API_KEY", os.environ["OPENROUTER_API_KEY"],
            "--setenv", "PYTHONPATH", "/work", "--chdir", "/work/holdout",
            f"{VENV}/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--junitxml=/work/junit.xml",
            "--rootdir=/work/holdout", *sel]
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(proc.communicate(), 900)
        results.append(_junit(work / "app_under_test" / "junit.xml", out.decode(errors="replace")))
    shutil.rmtree(home, ignore_errors=True)
    failed = sorted({f for r in results for f in r["failed"]})
    passed = results[0]["passed"]
    total = results[0]["total"]
    record = {"product_id": p.id, "version": version, "order_id": order_id, "run_id": p.run_id,
              "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repeats": repeats,
              "total": total, "passed": passed, "failed": failed, "pass": not failed and total > 0,
              "docs": {f: results[0]["docs"].get(f, "") for f in failed}, "seconds": round(time.time() - started, 1)}
    (p.checks / "gate").mkdir(exist_ok=True)
    (p.checks / "gate" / f"{version}-{int(time.time())}.json").write_text(json.dumps(record, indent=1))
    git(p.checks, "add", "-A")
    git(p.checks, "commit", "-q", "-m", f"Gate {version}: {passed}/{total} passed", check=False)
    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="gate", harness="pytest",
               model="", tokens_in=0, tokens_out=0, cost_usd=0, seconds=record["seconds"],
               outcome=f"{'pass' if record['pass'] else 'fail'} {passed}/{total}", commit=version)
    shutil.rmtree(work, ignore_errors=True)
    return record


def _junit(path: Path, output: str) -> dict:
    import xml.etree.ElementTree as ET
    res = {"total": 0, "passed": 0, "failed": [], "docs": {}, "output": output[-3000:]}
    if not path.exists():
        res["failed"] = ["collection_error"]
        res["docs"]["collection_error"] = output[-1500:]
        return res
    root = ET.parse(path).getroot()
    for tc in root.iter("testcase"):
        res["total"] += 1
        name = f"{tc.get('classname', '').split('.')[-1]}::{tc.get('name')}"
        bad = tc.find("failure") is not None or tc.find("error") is not None
        if bad:
            res["failed"].append(name)
        elif tc.find("skipped") is None:
            res["passed"] += 1
    return res


def failure_feedback(p: Product, record: dict) -> str:
    """What the builder sees: rule ids and the behaviour sentence from each failing check's docstring."""
    import ast
    docs = {}
    for f in p.checks.glob("test_*.py"):
        try:
            tree = ast.parse(f.read_text())
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test"):
                docs[f"{f.stem}::{node.name}"] = (ast.get_docstring(node) or "").split("\n")[0]
    lines = []
    for name in record["failed"]:
        doc = docs.get(name) or docs.get(name.split("::")[-1]) or ""
        if name == "collection_error":
            lines.append("- The checks could not import or run the app (check app/handlers.py imports and function names).")
        else:
            lines.append(f"- {doc or name.split('::')[-1].replace('_', ' ')}")
    return "\n".join(sorted(set(lines)))
