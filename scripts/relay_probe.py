"""Print one line a minute with how long the Sim Hours relay takes; exit after 3 fast answers in a row."""
import asyncio, os, sys, time
sys.path.insert(0, "."); from dotenv_min import load; load()
from harness.minimcp import MiniMcp
async def main():
    good = 0
    while good < 3:
        t = time.time()
        try:
            c = MiniMcp(os.environ["SIMHOURS_RELAY_URL"], os.environ["SIMHOURS_RELAY_KEY"], timeout=45)
            await asyncio.wait_for(c.connect(), 45); t1 = time.time()
            await asyncio.wait_for(c.list_tools(), 45)
            took = (t1 - t, time.time() - t1)
            good = good + 1 if max(took) < 3 else 0
            print(time.strftime("%H:%M:%S", time.gmtime()), f"connect {took[0]:.1f}s call {took[1]:.1f}s", flush=True)
        except Exception as e:
            good = 0
            print(time.strftime("%H:%M:%S", time.gmtime()), f"failed after {time.time() - t:.0f}s: {type(e).__name__} {str(e)[:80]}", flush=True)
        await asyncio.sleep(60)
    print("relay looks healthy again", flush=True)
asyncio.run(main())
