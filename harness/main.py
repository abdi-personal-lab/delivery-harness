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
from .pipeline import Pipeline  # noqa: E402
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
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    task = asyncio.create_task(door.run())
    pipeline.resume()
    logging.info("harness up; polling the relay")
    await stop.wait()
    door.stopping = True
    runtime.stop_all()
    task.cancel()


if __name__ == "__main__":
    asyncio.run(main())
