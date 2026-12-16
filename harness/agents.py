"""Run a coding agent (Pi, headless) inside a bubblewrap sandbox that sees only one work folder.

The sandbox is the reason the holdout checks stay hidden: the builder's file system holds the
product repository and nothing else from this machine (no checks, no harness state, no secrets
except the model key it needs).
"""
import asyncio
import json
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PI = ROOT / "tools" / "node_modules" / ".bin" / "pi"
NODE_DIR = Path(os.path.realpath(shutil.which("node") or "/usr/bin/node")).parent.parent
VENV = ROOT / ".venv"
ROUTER_PLUGIN = Path.home() / "projects" / "routed-harness" / "plugin" / "routed-harness"


@dataclass
class AgentResult:
    ok: bool = False
    text: str = ""
    calls: int = 0
    input: int = 0
    cache_read: int = 0
    cache_write: int = 0
    output: int = 0
    usd: float = 0.0
    seconds: float = 0.0
    error: str = ""
    model: str = ""
    tools_used: list = field(default_factory=list)


def _bwrap_args(work: Path, home: Path) -> list[str]:
    args = ["bwrap", "--die-with-parent", "--unshare-all", "--share-net",
            "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
    for p in ("/usr", "/bin", "/lib", "/lib64", "/sbin"):
        if os.path.exists(p):
            args += ["--ro-bind", p, p]
    for p in ("/etc/resolv.conf", "/etc/hosts", "/etc/ssl", "/etc/ca-certificates", "/etc/passwd",
              "/etc/group", "/etc/nsswitch.conf", "/etc/alternatives", "/etc/localtime"):
        if os.path.exists(p):
            args += ["--ro-bind", p, p]
    args += ["--ro-bind", str(NODE_DIR), "/opt/node",
             "--ro-bind", str(ROOT / "tools"), "/opt/tools",
             "--ro-bind", str(VENV), str(VENV),  # the venv's python links to /usr/bin/python3.12
             "--bind", str(home), "/home/agent",
             "--bind", str(work), "/work",
             "--chdir", "/work",
             "--clearenv",
             "--setenv", "HOME", "/home/agent",
             "--setenv", "PATH", f"/opt/node/bin:/opt/tools/node_modules/.bin:{VENV}/bin:/usr/bin:/bin",
             "--setenv", "LANG", "C.UTF-8"]
    return args


async def run_pi(work: Path, prompt: str, model: str, effort: str = "medium",
                 timeout_s: int = 900, pin_host: str = "", extra_env: dict | None = None) -> AgentResult:
    """model is "<provider>/<model id>", for example "openrouter/deepseek/deepseek-v4.1-flash-1017"."""
    res = AgentResult(model=model)
    provider, model_id = model.split("/", 1)
    home = Path(tempfile.mkdtemp(prefix="agent-home-"))
    # Week 1's routing plugin, in child mode: it only pins the OpenRouter host and keeps its floors.
    if ROUTER_PLUGIN.exists():
        shutil.copytree(ROUTER_PLUGIN, home / ".pi" / "agent" / "extensions" / "routed-harness",
                        ignore=shutil.ignore_patterns("node_modules", "tests"))
    shutil.copytree(ROOT / "harness" / "pi-ext" / "cap-output", home / ".pi" / "agent" / "extensions" / "cap-output")
    env = ["--setenv", "OPENROUTER_API_KEY", os.environ["OPENROUTER_API_KEY"],
           "--setenv", "ROUTED_CHILD", "1", "--setenv", "ROUTED_PIN_HOST", pin_host]
    for k, v in (extra_env or {}).items():
        env += ["--setenv", k, v]
    cmd = _bwrap_args(work, home) + env + [
        "/opt/tools/node_modules/.bin/pi", "--mode", "json", "-p", "--no-session",
        "--provider", provider, "--model", model_id, "--thinking", effort, prompt]
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.DEVNULL,
                                                stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.PIPE, limit=16 * 1024 * 1024)
    last_stop, last_err, stderr_tail = "", "", b""

    async def read_out():
        nonlocal last_stop, last_err
        async for raw in proc.stdout:
            try:
                e = json.loads(raw)
            except ValueError:
                continue
            if e.get("type") == "tool_execution_start":
                res.tools_used.append(e.get("toolName", ""))
            if e.get("type") != "message_end" or (e.get("message") or {}).get("role") != "assistant":
                continue
            m = e["message"]
            u = m.get("usage") or {}
            res.calls += 1
            res.input += u.get("input", 0)
            res.cache_read += u.get("cacheRead", 0)
            res.cache_write += u.get("cacheWrite", 0)
            res.output += u.get("output", 0)
            res.usd += (u.get("cost") or {}).get("total", 0)
            last_stop = m.get("stopReason", "")
            last_err = m.get("errorMessage", "")
            text = "\n".join(c.get("text", "") for c in m.get("content", []) if c.get("type") == "text")
            if text.strip():
                res.text = text

    async def read_err():
        nonlocal stderr_tail
        async for raw in proc.stderr:
            stderr_tail = (stderr_tail + raw)[-2000:]

    try:
        await asyncio.wait_for(asyncio.gather(read_out(), read_err(), proc.wait()), timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        res.error = f"timed out after {timeout_s} s"
    finally:
        if proc.returncode is None:  # a cancelled or timed-out stage stops its agent too
            proc.kill()
        shutil.rmtree(home, ignore_errors=True)
    res.seconds = round(time.monotonic() - started, 1)
    if not res.error:
        res.ok = proc.returncode == 0 and last_stop == "stop"
        if not res.ok:
            res.error = (f"exit {proc.returncode}: {stderr_tail.decode(errors='replace')[-500:]}"
                         if proc.returncode else f"last reply ended with {last_stop!r} {last_err}")
    return res
