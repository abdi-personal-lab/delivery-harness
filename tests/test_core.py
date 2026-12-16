import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "templates" / "app")]
os.environ.setdefault("SIMHOURS_RELAY_URL", "https://example.invalid")
os.environ.setdefault("SIMHOURS_RELAY_KEY", "x")
from harness.frontdoor import FrontDoor  # noqa: E402
from harness.mcpc import ToolError, unwrap  # noqa: E402
from harness.store import Store  # noqa: E402


class FakeRuntime:
    def __init__(self):
        self.version, self.calls = "1.0.0", []

    async def forward(self, pid, path, body, timeout):
        self.calls.append((self.version, body["request_id"]))
        await asyncio.sleep(0.01)
        return self.version, {"status": "handled", "summary": "done"}


class FakePipeline:
    def __init__(self):
        self.holding, self.on_release, self.started = set(), None, []

    def resolve_product(self, pid, run_id):
        return pid or f"p-{run_id}"

    def new_product_id(self, a):
        return f"p-{a['run_id']}"

    def start(self, oid):
        self.started.append(oid)


def make(tmp_path):
    rt, pl = FakeRuntime(), FakePipeline()
    return FrontDoor(Store(tmp_path / "h.db"), rt, pl), rt, pl


def ticket(rid, run):
    return {"product_id": f"p-{run}", "request_id": rid, "kind": "ticket.created", "virtual_now": "t", "payload": {}, "_run_id": run}


async def test_same_ids_in_two_runs_are_two_orders_and_two_deliveries(tmp_path):
    door, rt, pl = make(tmp_path)
    for run in ("run-aaaaaaaaaaaa", "run-bbbbbbbbbbbb"):
        a = {"order_id": "order-1", "run_id": run, "kind": "new_product"}
        assert await door.submit_order(a) == await door.submit_order(a)
        first = await door.deliver(ticket("TK-1", run), 60)
        assert first["request_id"] == "TK-1"
        assert await door.deliver(ticket("TK-1", run), 60) == first
    assert len(pl.started) == 2 and len(rt.calls) == 2


async def test_concurrent_repeat_acts_once(tmp_path):
    door, rt, _ = make(tmp_path)
    a, b = await asyncio.gather(door.deliver(ticket("TK-1", "r"), 60), door.deliver(ticket("TK-1", "r"), 60))
    assert a == b and len(rt.calls) == 1


async def test_tickets_during_a_change_wait_for_the_new_version(tmp_path):
    door, rt, pl = make(tmp_path)
    await door.submit_order({"order_id": "c-1", "run_id": "r", "kind": "change", "product_id": "p-r"})
    held = await door.deliver(ticket("TK-2", "r"), 60)
    assert held["status"] == "deferred" and rt.calls == []
    assert await door.deliver(ticket("TK-2", "r"), 60) == held
    rt.version = "1.1.0"
    pl.holding.discard("p-r")
    await pl.on_release("p-r")
    assert rt.calls == [("1.1.0", "TK-2")]
    assert await door.deliver(ticket("TK-2", "r"), 60) == held and len(rt.calls) == 1
    row = door.store.one("select * from deliveries")
    assert row["served_by_version"] == "1.1.0" and row["status"] == "handled"


async def test_a_slow_app_is_accepted_in_time_and_still_finishes_once(tmp_path):
    door, rt, _ = make(tmp_path)

    async def slow(pid, path, body, timeout):
        rt.calls.append(body["request_id"])
        await asyncio.sleep(5.3)
        return "1.0.0", {"status": "handled", "summary": "refunded"}
    rt.forward = slow
    out = await door.deliver(ticket("TK-9", "r"), 1)
    assert out["status"] == "deferred"
    assert await door.deliver(ticket("TK-9", "r"), 1) == out
    await asyncio.sleep(0.6)
    row = door.store.one("select * from deliveries")
    assert rt.calls == ["TK-9"] and row["status"] == "handled" and "refunded" in row["summary"]


def env(status, resp):
    return {"ok": True, "data": {"status": status, "response": resp}, "error": None}


def test_unwrap_refuses_every_status_but_ok():
    assert unwrap("t", env("ok", {"a": 1})) == {"a": 1}
    for s in ("error", "unavailable"):
        with pytest.raises(ToolError):
            unwrap("t", env(s, {"error": "x"}))


async def test_app_world_retries_an_unavailable_service(monkeypatch):
    from runtime import world as w
    real_sleep = asyncio.sleep
    monkeypatch.setattr(w.asyncio, "sleep", lambda _s: real_sleep(0))
    world = w.World("https://example.invalid", "t")
    answers = [env("unavailable", {"error": "service_unavailable", "status": 503})] * 3 + [env("ok", {"ok": True})]
    seen = []

    async def call_tool(tool, args, timeout=None):
        seen.append(args)
        a = answers.pop(0)
        return a, False, json.dumps(a)
    monkeypatch.setattr(world.mcp, "call_tool", call_tool)
    assert await world.call("helpdesk_reply", {"idempotency_key": "k"}) == {"ok": True}
    assert len(seen) == 4 and all(a == {"idempotency_key": "k"} for a in seen)
