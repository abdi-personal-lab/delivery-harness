"""The world's services over MCP, with the app token. Retries transient failures (503, time-outs)
with the same arguments, so a state-changing call keeps its idempotency_key on every attempt."""
import asyncio
import json
import os

from runtime.minimcp import MiniMcp

TRANSIENT = ("503", "502", "500", "unavailable", "timeout", "timed out", "temporarily", "try again", "rate limit", "outage", "overloaded")


class WorldError(Exception):
    """A tool answered with an error. .code is the error code when the tool gave one."""
    def __init__(self, tool, message):
        super().__init__(f"{tool}: {message}")
        self.tool, self.message = tool, message
        self.code = ""
        try:
            d = json.loads(message)
            err = d.get("error") if isinstance(d, dict) else None
            self.code = (err.get("code") if isinstance(err, dict) else (err if isinstance(err, str) else d.get("code"))) or ""
        except (ValueError, AttributeError):
            pass


class World:
    def __init__(self, url: str | None = None, token: str | None = None):
        self.mcp = MiniMcp(url or os.environ["WORLD_MCP_URL"], token or os.environ["APP_TOKEN"], timeout=60)
        self.calls: list[dict] = []

    async def list_tools(self):
        return await self.mcp.list_tools()

    async def call(self, tool: str, args: dict | None = None, attempts: int = 11) -> dict:
        args = dict(args or {})
        delay = 0.5
        for attempt in range(attempts):
            try:
                data, is_error, text = await self.mcp.call_tool(tool, args)
            except Exception as e:  # transport trouble: reconnect and retry with the same arguments
                await self.mcp.reset()
                if attempt == attempts - 1:
                    raise WorldError(tool, f"transport: {e}")
                await asyncio.sleep(delay)
                delay = min(delay * 2, 4)
                continue
            if is_error:
                if any(t in text.lower() for t in TRANSIENT) and attempt < attempts - 1:
                    await asyncio.sleep(delay)
                    delay = min(delay * 2, 4)
                    continue
                raise WorldError(tool, text)
            # Sim Hours wraps each answer: {"ok", "data": {"status", "response"}, "error"}.
            if isinstance(data, dict) and isinstance(data.get("data"), dict) and "response" in data["data"]:
                inner = data["data"]
                if inner.get("status", "ok") != "ok" or data.get("ok") is False:
                    msg = json.dumps(inner.get("response") if inner.get("response") is not None else data.get("error"))
                    if any(t in msg.lower() for t in TRANSIENT) and attempt < attempts - 1:
                        await asyncio.sleep(delay)
                        delay = min(delay * 2, 4)
                        continue
                    raise WorldError(tool, msg)
                data = inner.get("response")
            data = normalize(tool, data)
            self.calls.append({"tool": tool, "args": args})
            return data
        raise WorldError(tool, "gave up after retries")


def normalize(tool: str, data):
    """Platform adapter: give app code one stable shape. payments_get_order answers {"order": {...}}
    with lines keyed by line id; the app gets the order itself with lines as a list (line_id kept)."""
    if tool == "payments_get_order" and isinstance(data, dict):
        order = data.get("order") if isinstance(data.get("order"), dict) else data
        lines = order.get("lines")
        if isinstance(lines, dict):
            order = {**order, "lines": [{"line_id": k, **(v or {})} for k, v in lines.items()]}
        return order
    return data
