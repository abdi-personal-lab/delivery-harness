"""Start the harness: python -m harness.main"""
import asyncio
import logging
import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv_min import load  # noqa: E402

load(str(ROOT / ".env"))
from .frontdoor import FrontDoor  # noqa: E402
from .llm import BACKEND, balance  # noqa: E402
from .pipeline import MIN_START_USD, NO_LLM, Pipeline  # noqa: E402
from .runtime import Runtime  # noqa: E402
from .store import Store  # noqa: E402

(ROOT / "logs").mkdir(exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                    handlers=[logging.FileHandler(ROOT / "logs" / "harness.log"), logging.StreamHandler()])
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("mcp").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)


async def main():
    store = Store()
    runtime = Runtime(store)
    pipeline = Pipeline(store, runtime)
    door = FrontDoor(store, runtime, pipeline)
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    def on_signal(sig):
        logging.warning("stopping: received %s", signal.Signals(sig).name)
        stop.set()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        loop.add_signal_handler(sig, on_signal, sig)
    task = asyncio.create_task(door.run())
    if BACKEND == "claude-code" and not NO_LLM:
        from .claude_code import gateway
        from .llm import MODELS
        await gateway(MODELS["app"].split("/", 1)[1])
    await pipeline.restore_live()
    pipeline.resume()
    left = await balance() if BACKEND == "openrouter" else None
    logging.info("models: %s", "none (NO_LLM)" if NO_LLM else BACKEND)
    if BACKEND == "openrouter":
        logging.info("OpenRouter balance: %s", "unknown" if left is None else f"${left:.2f}")
    if left is not None and left < MIN_START_USD:
        logging.warning("balance is below $%.2f: do not start a run", MIN_START_USD)
    logging.info("harness up; polling the relay")
    await stop.wait()
    door.stopping = True
    runtime.stop_all()
    task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
