import asyncio, os, json
from dotenv_min import load
from harness.mcpc import McpClient
async def main():
    load()
    c = McpClient(os.environ["SIMHOURS_RELAY_URL"], os.environ["SIMHOURS_RELAY_KEY"])
    for t in await c.list_tools():
        print(t.name, json.dumps(t.input_schema)[:300])
    print(await c.call("endpoint_inbox_next", {"wait_s": 1}))
    await c.close()
asyncio.run(main())
