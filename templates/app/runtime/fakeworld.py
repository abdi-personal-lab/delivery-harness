"""A scripted world for tests. Responses are dicts or functions of the call's args. Every call is
recorded. A state-changing call repeated with the same idempotency_key returns the first result,
as the real services do."""
import copy

from runtime.world import WorldError


class FakeWorld:
    def __init__(self, responses: dict | None = None, fail: dict | None = None):
        self.responses = dict(responses or {})
        self.fail = dict(fail or {})  # tool -> number of transient failures before success
        self.calls: list[dict] = []
        self._by_key: dict = {}

    async def call(self, tool: str, args: dict | None = None, attempts: int = 5) -> dict:
        args = copy.deepcopy(args or {})
        key = args.get("idempotency_key")
        if key and (tool, key) in self._by_key:
            return self._by_key[(tool, key)]
        while self.fail.get(tool, 0) > 0:
            self.fail[tool] -= 1
            attempts -= 1
            if attempts <= 0:
                raise WorldError(tool, "503 service unavailable")
        self.calls.append({"tool": tool, "args": args})
        r = self.responses.get(tool, {"ok": True})
        if callable(r):
            r = r(args)
        if isinstance(r, Exception):
            raise r
        if key:
            self._by_key[(tool, key)] = r
        return r

    def called(self, tool: str) -> list[dict]:
        return [c["args"] for c in self.calls if c["tool"] == tool]
