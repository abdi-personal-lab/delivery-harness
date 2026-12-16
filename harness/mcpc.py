"""The harness's MCP client: a thin wrapper over MiniMcp (plain JSON-RPC over HTTP)."""
import json
from types import SimpleNamespace

from .minimcp import McpHttpError, MiniMcp


class ToolError(Exception):
    def __init__(self, tool: str, message: str):
        super().__init__(f"{tool}: {message}")
        self.tool = tool
        self.message = message


class McpClient:
    def __init__(self, url: str, token: str, timeout: float = 60.0):
        self.url, self.token, self.timeout = url, token, timeout
        self.mcp = MiniMcp(url, token, timeout)

    async def connect(self):
        await self.mcp.connect()

    async def close(self):
        await self.mcp.reset()

    async def list_tools(self):
        return [SimpleNamespace(name=t["name"], description=t.get("description", ""),
                                input_schema=t.get("inputSchema", {})) for t in await self.mcp.list_tools()]

    async def call(self, name: str, args: dict | None = None, timeout: float | None = None):
        try:
            data, is_error, text = await self.mcp.call_tool(name, args or {}, timeout=timeout or self.timeout)
        except McpHttpError as e:
            raise ToolError(name, str(e))
        if is_error:
            raise ToolError(name, text or json.dumps(data))
        return unwrap(name, data)


def unwrap(name: str, data):
    """Sim Hours wraps a tool's answer: {"ok", "data": {"status", "response", ...}, "error"}. Return the
    response; raise ToolError when the status is an error."""
    if isinstance(data, dict) and isinstance(data.get("data"), dict) and "response" in data["data"]:
        inner = data["data"]
        resp = inner.get("response")
        if inner.get("status", "ok") != "ok" or data.get("ok") is False:
            raise ToolError(name, json.dumps(resp if resp is not None else data.get("error")))
        return resp
    if isinstance(data, dict) and data.get("ok") is False:
        raise ToolError(name, json.dumps(data.get("error")))
    return data
