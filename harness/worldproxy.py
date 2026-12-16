"""A loopback proxy to the practice copy of the world's services, so building agents can look at real
data shapes without holding the factory token. Discovery and release tools are refused."""
import asyncio
import json
import socket

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from .mcpc import McpClient

DENY = {"ask_person", "mark_build_complete", "report_change_live"}


class WorldProxy:
    def __init__(self, world: McpClient):
        self.world = world
        self.port = None
        self.server = None
        self.log: list[dict] = []

    async def handle(self, request: Request):
        body = await request.json()
        if body.get("list"):
            tools = await self.world.list_tools()
            return JSONResponse([{"name": t.name, "description": t.description, "input_schema": t.input_schema}
                                 for t in tools if t.name not in DENY])
        tool, args = body.get("tool", ""), body.get("args") or {}
        if tool in DENY:
            return JSONResponse({"error": f"{tool} is not available to builders"}, status_code=403)
        try:
            out = await self.world.call(tool, args)
            self.log.append({"tool": tool, "args": args, "ok": True})
            return JSONResponse(out if isinstance(out, (dict, list)) else {"result": out})
        except Exception as e:
            self.log.append({"tool": tool, "args": args, "ok": False, "error": str(e)[:300]})
            return JSONResponse({"error": str(e)[:2000]}, status_code=400)

    async def start(self) -> str:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        app = Starlette(routes=[Route("/", self.handle, methods=["POST"])])
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        asyncio.create_task(self.server.serve())
        while not self.server.started:
            await asyncio.sleep(0.05)
        return f"http://127.0.0.1:{self.port}/"

    async def stop(self):
        if self.server:
            self.server.should_exit = True
