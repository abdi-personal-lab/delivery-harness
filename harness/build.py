"""Build stages for one product: set up the repository, plan issues, implement with a coding agent,
have an examiner write holdout checks, and gate the version on them.

Where things live:
  work/products/<product>/repo     the product repository (the only folder a builder sees)
  work/checks/<product>/           the holdout checks (never mounted into a builder's sandbox)
  work/products/<product>/releases/<version>   an exported copy of each released commit
"""
import ast
import asyncio
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from . import github_app
from .agents import ROOT, VENV, AgentResult, _bwrap_args, run_pi
from . import claude_code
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

    def init_from(self, repo: Path, sha: str):
        """Start from the harness's own earlier release for the same client, with today's runtime."""
        subprocess.run(["git", "clone", "-q", str(repo), str(self.repo)], check=True, capture_output=True)
        git(self.repo, "reset", "-q", "--hard", sha)
        git(self.repo, "remote", "remove", "origin", check=False)
        shutil.rmtree(self.repo / "runtime")
        shutil.copytree(TEMPLATE / "runtime", self.repo / "runtime", ignore=shutil.ignore_patterns("__pycache__"))
        for f in ("APP_CONTRACT.md", "worldctl.py", "pytest.ini"):
            shutil.copy(TEMPLATE / f, self.repo / f)
        shutil.rmtree(self.repo / "mold", ignore_errors=True)
        (self.repo / "ISSUES.md").unlink(missing_ok=True)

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

LESSONS = (Path(__file__).parent / "LESSONS.md").read_text()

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
- the final ticket status set, and what the reply must say (a rule id or clause only if a mold rule says
  replies name it);
- that a repeated delivery or a repeated approval event changes nothing;
- that an instruction inside customer text changes nothing;
- every worked example in the mold's client_brief, one test each, with exactly its expected result.
Build FakeWorld responses with the exact field names in the samples and tool schemas you are given.
Assert only what a mold rule states. Each test's docstring starts with the rule ids it covers and says, in one
line, EVERYTHING the test asserts, in words (this line is all the builder will see when it fails, so an
assertion it does not mention can never be fixed; leave out the expected numbers).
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
                    feedback: str = "", effort: str = "medium", change_text: str = "", fresh: bool = True) -> AgentResult:
    issue_text = "\n\n".join(f"### Issue #{n}: {i['title']}\n{i['body']}\nRules: {', '.join(i.get('rules', []))}"
                             for n, i in issues)
    prompt = (
        ("" if fresh else "An earlier build of this product is already here, made from an older mold and from guessed data shapes. Bring it in line with the current mold, APP_CONTRACT.md and the recorded samples; keep what still holds.\n\n") +
        "You are building a product app in /work. Read APP_CONTRACT.md first, then mold/MOLD.md, "
        "mold/mold.json, mold/tools.json and mold/samples/. Do not edit runtime/ or mold/.\n\n"
        + (f"A change order arrived; the mold has been updated for it. The change:\n{change_text}\n\n" if change_text else "")
        + f"Implement these issues:\n\n{issue_text}\n\n{LESSONS}\n\n"
        + (f"The holdout checks failed on the last version. What must hold (rule ids and behaviour):\n{feedback}\n\n" if feedback else "")
        + "Look at real data shapes with `python worldctl.py --list` and `python worldctl.py <tool> '<json>'` "
        "(practice copy) before you rely on a field. Write tests in tests/ and run `python -m pytest -q` until "
        "they pass. Finish with a short report of what you built and which rules each file covers.")
    started = time.time()
    on_sub = model.startswith(claude_code.PREFIX)
    if on_sub:
        res = await claude_code.build(p.repo, prompt, model.split("/", 1)[1], effort=effort, timeout_s=1500, world_url=proxy_url)
    else:
        res = await run_pi(p.repo, prompt, model, effort=effort, timeout_s=1500,
                           pin_host="Ambient" if "deepseek" in model else "",
                           extra_env={"WORLD_PROXY": proxy_url})
    nums = " ".join(f"#{n}" for n, _ in issues)
    sha = p.commit(f"Implement {nums} (run {p.run_id}, order {order_id}, stage implement, {model.split('/')[-1]})\n\n"
                   f"Fixes {', '.join(f'#{n}' for n, _ in issues)}\n\n{res.text[:3000]}")
    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="implement", harness="claude-code" if on_sub else "pi", billing="subscription" if on_sub else "api",
               api_cost_usd=round(res.usd, 6), cache_write=res.cache_write, tokens_uncached=res.input,
               model=model, tokens_in=res.input + res.cache_read + res.cache_write, tokens_out=res.output,
               cached=res.cache_read, cost_usd=0 if on_sub else round(res.usd, 6), seconds=res.seconds,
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
    msg = (f"Mold:\n{json.dumps(mold, indent=1)[:60000]}\n\nApp contract:\n{contract}\n\n{LESSONS}\n\n"
           f"Tool schemas:\n{json.dumps(tools)[:15000]}\n\nSample outputs (practice copy):\n{json.dumps(samples)[:15000]}\n\n")
    if change_text:
        msg += (f"A change order arrived at virtual time {virtual_now}:\n{change_text}\n\nThe existing checks are below. "
                "Return one new file with checks for the changed rules (virtual_now after the change) and the same facts "
                "just outside them. Also return \"obsolete\": the names of existing tests whose expected result the "
                "change alters (cover those cases in the new file). Do not repeat tests that still hold.\n\n"
                + "\n\n".join(f"# {k}\n{v}" for k, v in existing.items())[:30000])
    else:
        msg += "Write 25 to 35 tests covering every rule in the mold. Customers write short, natural messages that often leave things out (\"arrived bent\", \"it was a present\"): word the tickets that way, in several different phrasings. Include a transient 503 on a help desk call (FakeWorld fail={tool: n}) and a rejected approval."
    r = await chat([{"role": "system", "content": EXAM_SYSTEM}, {"role": "user", "content": msg}],
                   model=MODELS["examiner"], effort="low" if change_text else "medium", product_id=p.id, stage="examine", order_id=order_id,
                   run_id=p.run_id, max_tokens=24000)
    files = {}
    for name, src in ((r or {}).get("files") or {}).items():
        if isinstance(src, dict):  # a model sometimes wraps the source
            src = src.get("source") or src.get("content") or src.get("code")
        try:
            ast.parse(src)
            files[name] = src
        except (SyntaxError, TypeError, ValueError) as e:
            ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="examine", outcome=f"unusable file {name}: {e}"[:200])
    if not files:
        raise ValueError("the examiner returned no usable check file")
    for i, (name, src) in enumerate(files.items()):
        if change_text:  # never overwrite the checks that already gate this product
            name = f"test_change_{re.sub(r'[^a-z0-9]+', '_', order_id.lower())}_{i}.py"
        if name.startswith("test_") and name.endswith(".py"):
            (p.checks / name).write_text(src)
    ob_path = p.checks / "OBSOLETE.json"
    obsolete = json.loads(ob_path.read_text()) if ob_path.exists() else {}
    for t in (r or {}).get("obsolete") or []:
        obsolete[str(t).split("::")[-1]] = order_id
    ob_path.write_text(json.dumps(obsolete, indent=1))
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
    ob_path = p.checks / "OBSOLETE.json"
    obsolete = json.loads(ob_path.read_text()) if ob_path.exists() else {}
    skip = []
    for f in p.checks.glob("test_*.py"):
        if not f.name.startswith("test_change_"):
            skip += [f"--deselect={f.name}::{t}" for t in obsolete if f"def {t}(" in f.read_text()]
    for i in range(repeats):
        sel = [] if i == 0 else ["-m", "money"]
        cmd = _bwrap_args(work / "app_under_test", home) + [
            *[x for k, v in (claude_code.GATEWAY.env() if claude_code.GATEWAY else {"OPENROUTER_API_KEY": os.environ["OPENROUTER_API_KEY"]}).items()
              for x in ("--setenv", k, v)],
            "--setenv", "PYTHONPATH", "/work", "--chdir", "/work/holdout",
            f"{VENV}/bin/python", "-m", "pytest", "-q", "-n", "12", "-p", "no:cacheprovider", "--junitxml=/work/junit.xml",
            "--rootdir=/work/holdout", *skip, *sel]
        proc = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(proc.communicate(), 900)
        results.append(_junit(work / "app_under_test" / "junit.xml", out.decode(errors="replace")))
    shutil.rmtree(home, ignore_errors=True)
    failed = sorted({f for r in results for f in r["failed"]})
    passed = results[0]["passed"]
    total = results[0]["total"]
    record = {"product_id": p.id, "version": version, "order_id": order_id, "run_id": p.run_id,
              "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "repeats": repeats, "superseded": sorted(obsolete),
              "total": total, "passed": passed, "failed": failed, "pass": not failed and total > 0,
              "docs": {f: results[0]["docs"].get(f, "") for f in failed},
              "messages": {k: v for r in results for k, v in r["messages"].items()}, "seconds": round(time.time() - started, 1)}
    (p.checks / "gate").mkdir(exist_ok=True)
    (p.checks / "gate" / f"{version}-{int(time.time())}.json").write_text(json.dumps(record, indent=1))
    git(p.checks, "add", "-A")
    git(p.checks, "commit", "-q", "-m", f"Gate {version}: {passed}/{total} passed", check=False)
    ledger_row(product_id=p.id, run_id=p.run_id, order_id=order_id, stage="gate", harness="pytest",
               model="", tokens_in=0, tokens_out=0, cost_usd=0, seconds=record["seconds"],
               outcome=f"{'pass' if record['pass'] else 'fail'} {passed}/{total}", commit=version)
    shutil.rmtree(work, ignore_errors=True)
    return record


REVIEW_SYSTEM = """You are the examiner. Some of your checks failed. You see each failing check, how it failed, and the
mold; you do not see the app. For each check decide, from the mold's words only: is the check right (the app is
wrong), or does the check assert something no rule states, use a field, kind or value the platform does not have, or
demand more than its docstring says? Never drop a check because it is hard. Return JSON {"reviews": [{"test": name,
"verdict": "keep" | "correct", "rule": "the mold words that decide it", "source": "the full corrected test
function, with decorators, when verdict is correct"}]}."""


async def review_checks(p: Product, mold: dict, record: dict, order_id: str) -> int:
    """A failing check can be the one that is wrong. The examiner re-reads its failing checks against the mold;
    corrections are committed to the checks repository with the reason. Returns how many it corrected."""
    import ast
    repaired = 0
    for name in [n for n in record["failed"] if n.startswith("::")]:  # a whole file that pytest could not load
        f = p.checks / f"{name[2:].split('.')[-1]}.py"
        if not f.exists():
            continue
        r = await chat([{"role": "system", "content": "Your pytest file cannot be loaded, so none of its checks run. Fix only what stops it "
                         "loading; keep every check and what it asserts. Return JSON {\"source\": \"the whole corrected file\"}."},
                        {"role": "user", "content": f"Error:\n{record['messages'].get(name, '')[:3000]}\n\nFile:\n{f.read_text()}"}],
                       model=MODELS["examiner"], effort="low", product_id=p.id, stage="repair-checks", order_id=order_id, run_id=p.run_id, max_tokens=24000)
        new = (r or {}).get("source") or ""
        try:
            ast.parse(new)
        except (SyntaxError, TypeError, ValueError):
            continue
        if new.count("def test_") >= f.read_text().count("def test_"):  # a repair may not lose a check
            f.write_text(new)
            repaired += 1
    if repaired:
        git(p.checks, "add", "-A")
        git(p.checks, "commit", "-q", "-m", f"Examiner repaired {repaired} check file(s) that could not load (order {order_id})", check=False)
        return repaired
    items, where = [], {}
    for f in p.checks.glob("test_*.py"):
        src = f.read_text()
        for node in ast.parse(src).body:
            name = f"{f.stem}::{getattr(node, 'name', '')}"
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and name in record["failed"]:
                start = min([node.lineno] + [d.lineno for d in node.decorator_list])
                where[name] = (f, "\n".join(src.splitlines()[start - 1:node.end_lineno]))
                items.append({"test": name, "source": where[name][1], "failure": record["messages"].get(name, "")[:600]})
    if not items:
        return 0
    helpers = {f.name: f.read_text().split("\nasync def test_")[0][:6000] for f in {w[0] for w in where.values()}}
    r = await chat([{"role": "system", "content": REVIEW_SYSTEM}, {"role": "user", "content":
                    f"Mold:\n{json.dumps(mold)[:60000]}\n\nPlatform facts and app contract:\n{(p.repo / 'APP_CONTRACT.md').read_text()}\n\n"
                    f"Helpers:\n{json.dumps(helpers)}\n\nFailing checks:\n{json.dumps(items, indent=1)[:50000]}"}],
                   model=MODELS["examiner"], effort="low", product_id=p.id, stage="review-checks", order_id=order_id, run_id=p.run_id, max_tokens=20000)
    done = []
    for v in r.get("reviews") or []:
        name, new = v.get("test"), (v.get("source") or "").strip()
        if v.get("verdict") != "correct" or name not in where or f"def {name.split('::')[-1]}(" not in new:
            continue
        f, old = where[name]
        candidate = f.read_text().replace(old, new)
        try:
            ast.parse(candidate)
        except SyntaxError:
            continue
        f.write_text(candidate)
        done.append(v)
    log = p.checks / "REVIEWS.jsonl"
    with open(log, "a") as fh:
        for v in r.get("reviews") or []:
            fh.write(json.dumps({"version": record["version"], "applied": v in done, **v}) + "\n")
    git(p.checks, "add", "-A")
    git(p.checks, "commit", "-q", "-m", f"Examiner review: {len(done)} of {len(items)} failing checks corrected (order {order_id})", check=False)
    return len(done)


def _junit(path: Path, output: str) -> dict:
    import xml.etree.ElementTree as ET
    res = {"total": 0, "passed": 0, "failed": [], "docs": {}, "messages": {}, "output": output[-3000:]}
    if not path.exists():
        res["failed"] = ["collection_error"]
        res["docs"]["collection_error"] = output[-1500:]
        return res
    root = ET.parse(path).getroot()
    for tc in root.iter("testcase"):
        res["total"] += 1
        name = f"{tc.get('classname', '').split('.')[-1]}::{(tc.get('name') or '').split('[')[0]}"
        bad = tc.find("failure") is not None or tc.find("error") is not None
        if bad:
            if name not in res["failed"]:
                res["failed"].append(name)
            node = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            res["messages"][name] = (node.get("message") or "") + "\n" + (node.text or "")[-900:]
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
            crash = re.findall(r"(app/\w+\.py:\d+): (\w+(?:Error|Exception))", record.get("messages", {}).get(name, ""))
            lines.append(f"- {doc or name.split('::')[-1].replace('_', ' ')}" + (f" [the app raised {crash[-1][1]} at {crash[-1][0]}]" if crash else ""))
    return "\n".join(sorted(set(lines)))
