"""Claude Code on the owner's subscription, for every model job the harness has.

Nothing here is billed per token. Claude Code reports the tokens of every call and what they would cost at API list
price (costBasis "list"); both go to the ledger, so the API cost of a product can be read from it.

- ask():      one answer, no tools (questions, the mold, the checks, reviews, reading a ticket)
- build():    a coding agent in Claude Code's own sandbox. It sees only a copy of the product repository. The login,
              the holdout checks, the rest of this machine and the internet are out of its reach.
- Gateway:    an OpenAI-shaped address on loopback, so the product app reads tickets through the same subscription
              without holding any login."""
import asyncio
import json
import logging
import os
import secrets
import shutil
import socket
import tempfile
import time
from pathlib import Path

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Route

from .agents import ROOT, VENV, AgentResult
from .ledger import ledger_row

log = logging.getLogger("claude-code")
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
PREFIX = "claude-code/"
_slots = asyncio.Semaphore(int(os.environ.get("CLAUDE_PARALLEL", "14")))


def _env() -> dict:
    drop = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "OPENROUTER_API_KEY", "SIMHOURS_RELAY_KEY", "ANTHROPIC_API_KEY")
    env = {k: v for k, v in os.environ.items() if k not in drop}
    env["PATH"] = f"{ROOT}/tools/bin:{env.get('PATH', '')}"
    return env


def usage(d: dict) -> dict:
    """Tokens by kind and the API list price, summed over every model the call used."""
    m = (d.get("modelUsage") or {}).values()
    s = lambda k: sum(x.get(k) or 0 for x in m)  # noqa: E731
    return {"input": s("inputTokens"), "cache_read": s("cacheReadInputTokens"), "cache_write": s("cacheCreationInputTokens"),
            "output": s("outputTokens"), "api_cost_usd": round(d.get("total_cost_usd") or 0, 6)}


def record(u: dict, **row):
    ledger_row(harness="claude-code", billing="subscription", cost_usd=0, api_cost_usd=u["api_cost_usd"],
               tokens_in=u["input"] + u["cache_read"] + u["cache_write"], tokens_uncached=u["input"], cached=u["cache_read"],
               cache_write=u["cache_write"], tokens_out=u["output"], **row)


async def _run(args: list[str], prompt: str, cwd: str, timeout_s: float) -> dict:
    proc = await asyncio.create_subprocess_exec(CLAUDE, "-p", "--output-format", "json", "--no-session-persistence",
                                                "--strict-mcp-config", *args, cwd=cwd, env=_env(), stdin=asyncio.subprocess.PIPE,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(prompt.encode()), timeout_s)
    finally:
        if proc.returncode is None:
            proc.kill()
    try:
        d = json.loads(out)
        return d if isinstance(d, dict) else d[-1]
    except ValueError:
        raise RuntimeError(f"claude exited {proc.returncode}: {(err or out).decode(errors='replace')[-400:]}")


async def ask(system: str, user: str, *, model: str, effort: str | None = None, timeout_s: float = 900, **row) -> str:
    started = time.monotonic()
    args = ["--model", model, "--tools", "", "--setting-sources", "", "--system-prompt", system or "Answer the request."]
    if effort:
        args += ["--effort", effort]
    async with _slots:
        with tempfile.TemporaryDirectory(prefix="cc-ask-") as cwd:
            d = await _run(args, user, cwd, timeout_s)
    record(usage(d), model=PREFIX + model, seconds=round(time.monotonic() - started, 1),
           outcome="ok" if not d.get("is_error") else f"error: {str(d.get('result'))[:160]}", **{"commit": "", **row})
    if d.get("is_error"):
        raise RuntimeError(f"claude: {str(d.get('result'))[:300]}")
    return d.get("result") or ""


async def build(repo: Path, prompt: str, model: str, effort: str = "medium", timeout_s: int = 1500, world_url: str = "") -> AgentResult:
    """Run the coding agent on a copy of the repository outside the home folder, then bring its files back."""
    res, started = AgentResult(model=PREFIX + model), time.monotonic()
    top = Path(tempfile.mkdtemp(prefix="dh-build-"))
    work = top / "repo"
    shutil.copytree(repo, work, ignore=shutil.ignore_patterns(".git", "__pycache__", ".pytest_cache"))
    home = str(Path.home())
    settings = {
        "sandbox": {"enabled": True, "failIfUnavailable": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False,
                    "filesystem": {"denyRead": [home, "/tmp", "/var/tmp", "/mnt", "/media"], "allowRead": [str(work), str(VENV)]}},
        "permissions": {"allow": ["Bash", "Read", "Edit", "Write"], "deny": [f"Read(/{home}/**)", f"Edit(/{home}/**)", "WebFetch", "WebSearch"]},
    }
    (top / "settings.json").write_text(json.dumps(settings))
    args = ["--model", model, "--effort", effort, "--restricted", "--settings", str(top / "settings.json"),
            "--permission-mode", "acceptEdits", "--tools", "Bash,Read,Edit,Write,Glob,Grep"]
    (work / ".world").mkdir()
    mail = asyncio.create_task(_answer_world_calls(work / ".world", world_url))
    try:
        d = await _run(args, prompt.replace("/work", str(work)).replace("`python ", f"`{VENV}/bin/python "), str(work), timeout_s)
        u = usage(d)
        res.ok, res.text, res.calls = not d.get("is_error"), d.get("result") or "", d.get("num_turns") or 0
        res.input, res.cache_read, res.cache_write, res.output, res.usd = u["input"], u["cache_read"], u["cache_write"], u["output"], u["api_cost_usd"]
        res.error = "" if res.ok else str(d.get("result"))[:400]
    except asyncio.TimeoutError:
        res.error = f"timed out after {timeout_s} s (its tokens are not reported)"
    except RuntimeError as e:
        res.error = str(e)
    finally:
        mail.cancel()
        for item in list(repo.iterdir()):
            if item.name not in (".git", "runtime", "mold", "APP_CONTRACT.md", "ISSUES.md", ".gitignore"):
                shutil.rmtree(item) if item.is_dir() else item.unlink()
        for item in work.iterdir():
            if item.name not in ("runtime", "mold", "APP_CONTRACT.md", "ISSUES.md", ".gitignore", ".world"):
                (shutil.copytree if item.is_dir() else shutil.copy)(item, repo / item.name, **({"ignore": shutil.ignore_patterns("__pycache__", ".pytest_cache")} if item.is_dir() else {}))
        shutil.rmtree(top, ignore_errors=True)
    res.seconds = round(time.monotonic() - started, 1)
    return res


async def _answer_world_calls(box: Path, url: str):
    """The agent has no network. worldctl.py leaves a call in this folder; the harness makes it on the practice copy
    (its proxy refuses questions and releases) and leaves the answer beside it."""
    async with httpx.AsyncClient(timeout=60) as http:
        while True:
            for req in box.glob("*.req"):
                try:
                    text = (await http.post(url, json=json.loads(req.read_text()))).text if url else '{"error": "no practice copy"}'
                except Exception as e:
                    text = json.dumps({"error": str(e)[:300]})
                tmp = req.with_suffix(".out")
                tmp.write_text(text)
                tmp.rename(req.with_suffix(".res"))
                req.unlink(missing_ok=True)
            await asyncio.sleep(0.1)


class Gateway:
    """POST /v1/chat/completions on loopback, answered by ask(). The app gets a random key that works only here."""
    def __init__(self, model: str):
        self.model, self.key, self.port, self.labels = model, secrets.token_urlsafe(24), None, {}

    def env(self) -> dict:
        return {"MODEL_OPENAI_BASE_URL": f"http://127.0.0.1:{self.port}/v1", "MODEL_API_KEY": self.key, "MODEL_NAME": self.model}

    async def handle(self, request):
        if request.headers.get("authorization") != f"Bearer {self.key}":
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        b = await request.json()
        part = lambda role: "\n\n".join(m["content"] for m in b["messages"] if m["role"] == role)  # noqa: E731
        try:
            for limit in (14, 14, 20):  # a call that hangs is cut short and asked again, inside the app's own minute
                try:
                    text = await ask(part("system") + "\n\nReturn only the JSON object, with no other text.", part("user"),
                                     model=self.model, timeout_s=limit, stage="app-read", **self.labels)
                    break
                except asyncio.TimeoutError:
                    log.warning("a ticket read took over %d s; asking again", limit)
                    ledger_row(harness="claude-code", model=PREFIX + self.model, stage="app-read", seconds=limit,
                               outcome="timed out (its tokens are not reported)", **self.labels)
            else:
                raise RuntimeError("no answer in time")
            return JSONResponse({"choices": [{"message": {"role": "assistant", "content": text}}]})
        except Exception as e:
            log.warning("app read failed: %s", e)
            return JSONResponse({"error": str(e)[:300]}, status_code=503)

    async def start(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(Starlette(routes=[Route("/v1/chat/completions", self.handle, methods=["POST"])]),
                                               host="127.0.0.1", port=self.port, log_level="warning"))
        server.install_signal_handlers = lambda: None
        asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.05)


GATEWAY: Gateway | None = None


async def gateway(model: str) -> Gateway:
    global GATEWAY
    if GATEWAY is None:
        GATEWAY = Gateway(model)
        await GATEWAY.start()
    return GATEWAY
