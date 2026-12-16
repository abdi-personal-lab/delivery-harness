"""A minimal MCP client over Streamable HTTP: plain JSON-RPC POSTs, safe to share between tasks.

It sends initialize once, keeps the Mcp-Session-Id the server gives, and reads either a JSON or an
SSE answer. Tool results come back as (data, is_error, text)."""
import asyncio
import itertools
import json

import httpx

PROTOCOL = "2025-06-18"


class McpHttpError(Exception):
    pass


class MiniMcp:
    def __init__(self, url: str, token: str, timeout: float = 60.0):
        self.url, self.token = url, token
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0))
        self.session_id: str | None = None
        self.ids = itertools.count(1)
        self.lock = asyncio.Lock()
        self.ready = False

    def _headers(self):
        h = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
             "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOL}
        if self.session_id:
            h["Mcp-Session-Id"] = self.session_id
        return h

    @staticmethod
    def _read(resp: httpx.Response, want_id):
        ctype = resp.headers.get("content-type", "")
        if "text/event-stream" in ctype:
            for line in resp.text.splitlines():
                if line.startswith("data:"):
                    try:
                        msg = json.loads(line[5:].strip())
                    except ValueError:
                        continue
                    if msg.get("id") == want_id:
                        return msg
            raise McpHttpError("no answer in the event stream")
        return resp.json() if resp.content else {}

    async def _post(self, method: str, params: dict | None = None, notify: bool = False, timeout: float | None = None):
        body = {"jsonrpc": "2.0", "method": method, **({"params": params} if params is not None else {})}
        rid = None
        if not notify:
            rid = next(self.ids)
            body["id"] = rid
        r = await self.http.post(self.url, json=body, headers=self._headers(), timeout=timeout)
        if r.status_code == 404 and self.session_id:
            self.ready, self.session_id = False, None
            raise McpHttpError("session expired")
        if r.status_code >= 400:
            raise McpHttpError(f"HTTP {r.status_code}: {r.text[:300]}")
        if "mcp-session-id" in r.headers:
            self.session_id = r.headers["mcp-session-id"]
        if notify:
            return None
        msg = self._read(r, rid)
        if "error" in msg:
            raise McpHttpError(json.dumps(msg["error"])[:500])
        return msg.get("result", {})

    async def connect(self):
        async with self.lock:
            if self.ready:
                return
            await self._post("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                            "clientInfo": {"name": "delivery-harness", "version": "0.1"}})
            await self._post("notifications/initialized", notify=True)
            self.ready = True

    async def list_tools(self) -> list[dict]:
        await self.connect()
        return (await self._post("tools/list", {})).get("tools", [])

    async def call_tool(self, name: str, args: dict, timeout: float | None = None):
        await self.connect()
        try:
            res = await self._post("tools/call", {"name": name, "arguments": args}, timeout=timeout)
        except McpHttpError as e:
            if "session expired" in str(e):
                await self.connect()
                res = await self._post("tools/call", {"name": name, "arguments": args}, timeout=timeout)
            else:
                raise
        text = "".join(c.get("text", "") for c in res.get("content") or [] if isinstance(c, dict))
        data = res.get("structuredContent")
        if data is None:
            try:
                data = json.loads(text) if text else {}
            except ValueError:
                data = {"text": text}
        return data, bool(res.get("isError")), text

    async def reset(self):
        self.ready, self.session_id = False, None
