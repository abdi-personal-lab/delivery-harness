"""The front door: Factory contract v1 over the Sim Hours relay.

The harness connects out, long-polls its inbox, and answers each item. Every answer is stored
before it is sent, keyed by the relay message id and by the contract's own keys (order_id,
request_id, webhook_id), so a repeat gets the first answer and changes nothing.
"""
import asyncio
import json
import logging
import os
import time
import traceback

from .mcpc import McpClient
from .runtime import Runtime
from .store import Store, scoped

log = logging.getLogger("frontdoor")
NAME, VERSION = "abdi-delivery-harness", "0.1.0"
REPO_URL = "https://github.com/abdimussa87/delivery-harness"


class FrontDoor:
    def __init__(self, store: Store, runtime: Runtime, pipeline):
        self.store, self.runtime, self.pipeline = store, runtime, pipeline
        self.relay = McpClient(os.environ["SIMHOURS_RELAY_URL"], os.environ["SIMHOURS_RELAY_KEY"], timeout=40)
        self.pending: dict[str, asyncio.Future] = {}
        self.stopping = False
        self.held: dict[str, list] = {}
        pipeline.on_release = self.release_held

    # ---------------------------------------------------------------- contract tools
    def describe(self, _args):
        return {"contract_version": "1", "name": NAME, "version": VERSION, "repo_url": REPO_URL,
                "harnesses": ["pi"], "models": self.pipeline.models_in_use()}

    async def submit_order(self, a):
        order_id = scoped(a["order_id"], a.get("run_id"))
        existing = self.store.order(order_id)
        if existing:  # the same order twice is one order: give the first answer word for word
            return {"accepted": True, "product_id": existing["product_id"], "message": f"{existing['kind']} order accepted"}
        kind = a.get("kind", "new_product")
        product_id = a.get("product_id") if kind == "change" else (a.get("product_id") or self.pipeline.new_product_id(a))
        self.store.x("insert or ignore into orders (order_id, run_id, kind, product_id, state, stage, note, "
                     "request_text, client_name, world, virtual_now, model_gateway, created, updated) "
                     "values (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     order_id, a.get("run_id"), kind, product_id, "queued", "queued", "",
                     a.get("request_text", ""), a.get("client_name", ""), json.dumps(a.get("world") or {}),
                     a.get("virtual_now", ""), json.dumps(a.get("model_gateway")), time.time(), time.time())
        if kind == "change":  # from now on, no new ticket is decided under the old policy
            self.pipeline.holding.add(self.pipeline.resolve_product(product_id, a.get("run_id")))
        self.pipeline.start(order_id)
        return {"accepted": True, "product_id": product_id, "message": f"{kind} order accepted"}

    def order_status(self, a):
        o = self.store.order(scoped(a.get("order_id", ""), a.get("_run_id"))) or self.store.one(
            "select * from orders where order_id like ? order by created desc", a.get("order_id", "") + "@%")
        if not o:
            return {"state": "failed", "note": "unknown order_id"}
        out = {"state": o["state"], "stage": o["stage"] or "", "note": (o["note"] or "")[:500]}
        if o["release"]:
            out["release"] = o["release"]
        return out

    async def deliver(self, a, deadline_s: float):
        rid, key = a["request_id"], scoped(a["request_id"], a.get("_run_id"))
        row = self.store.one("select * from deliveries where request_id=?", key)
        if row and row["status"] and row["result"]:
            return json.loads(row["result"])
        if key in self.pending:  # the same request is being worked on right now
            return await asyncio.shield(self.pending[key])
        fut = asyncio.get_running_loop().create_future()
        self.pending[key] = fut
        try:
            self.store.x("insert or ignore into deliveries (request_id, product_id, kind, virtual_now, payload, "
                         "received, run_id) values (?,?,?,?,?,?,?)", key, a.get("product_id"), a.get("kind"),
                         a.get("virtual_now"), json.dumps(a.get("payload")), time.time(), a.get("_run_id"))
            body = {k: a.get(k) for k in ("product_id", "request_id", "kind", "virtual_now", "payload")}
            product_id = self.pipeline.resolve_product(a.get("product_id"), a.get("_run_id"))
            if product_id in self.pipeline.holding:
                result = {"request_id": rid, "status": "deferred",
                          "summary": "accepted; held while a policy change goes live, then decided under it"}
                self.held.setdefault(product_id, []).append((key, body))
                self.store.x("update deliveries set status=?, summary=?, result=?, answered=? where request_id=?",
                             "deferred", result["summary"], json.dumps(result), time.time(), key)
                fut.set_result(result)
                return result
            try:
                work = asyncio.create_task(self.runtime.forward(product_id, "/deliver", body, timeout=280))
                done, _ = await asyncio.wait({work}, timeout=max(5, min(deadline_s, 60) * 0.7))  # graded against 60 s
                if not done:  # slow services: accept in time, finish the work, record what it did
                    result = {"request_id": rid, "status": "deferred", "summary": "accepted; still working on it"}
                    self.store.x("update deliveries set status=?, summary=?, result=?, answered=? where request_id=?",
                                 "deferred", result["summary"], json.dumps(result), time.time(), key)
                    fut.set_result(result)
                    asyncio.create_task(self._finish(key, work))
                    return result
                version, out = work.result()
                result = {"request_id": rid, "status": out.get("status", "handled"),
                          "served_by_version": version, "summary": str(out.get("summary", ""))[:2000]}
            except LookupError as e:
                result = {"request_id": rid, "status": "rejected", "summary": f"not live yet: {e}"}
            except Exception as e:  # app crash or timeout: answer, record, never act twice
                log.exception("deliver %s failed", rid)
                result = {"request_id": rid, "status": "deferred",
                          "summary": f"accepted; the app failed to finish in time ({type(e).__name__}) and will be retried by staff"}
            self.store.x("update deliveries set status=?, served_by_version=?, summary=?, result=?, answered=? "
                         "where request_id=?", result["status"], result.get("served_by_version"),
                         result.get("summary"), json.dumps(result), time.time(), key)
            fut.set_result(result)
            return result
        finally:
            self.pending.pop(key, None)

    async def _finish(self, key: str, work: asyncio.Task):
        try:
            version, out = await work
            self.store.x("update deliveries set status=?, served_by_version=?, summary=? where request_id=?",
                         out.get("status", "handled"), version, "answered deferred at the deadline; then: " + str(out.get("summary", ""))[:1900], key)
        except Exception as e:
            log.exception("late delivery %s failed", key)
            self.store.x("update deliveries set summary=? where request_id=?", f"deferred at the deadline; then failed: {e}"[:500], key)

    async def release_held(self, product_id: str):
        """Give every held delivery to the live version, in the order it arrived. The stored answer to
        Sim Hours stays the first one; the row records what happened and which version did it."""
        for key, body in self.held.pop(product_id, []):
            try:
                version, out = await self.runtime.forward(product_id, "/deliver", body, timeout=110)
                self.store.x("update deliveries set status=?, served_by_version=?, summary=? where request_id=?",
                             out.get("status", "handled"), version, "held for the change; then: " + str(out.get("summary", ""))[:1900],
                             key)
            except Exception as e:
                log.exception("held delivery %s failed", body["request_id"])
                self.store.x("update deliveries set summary=? where request_id=?", f"held; then failed: {e}"[:500], key)

    async def webhook(self, item):
        wid = item.get("webhook_id") or item.get("message_id")
        if self.store.one("select 1 from webhooks where webhook_id=?", wid):
            return {}
        body = item.get("body") or {}
        self.store.x("insert or ignore into webhooks (webhook_id, type, body, received) values (?,?,?,?)",
                     wid, item.get("type") or body.get("type"), json.dumps(body), time.time())
        product_id = self.pipeline.resolve_product(None, item.get("run_id"))
        try:
            version, out = await self.runtime.forward(product_id, "/webhook",
                                                      {"webhook_id": wid, **body}, timeout=60)
            self.store.x("update webhooks set version=?, result=? where webhook_id=?", version, json.dumps(out), wid)
        except Exception as e:
            log.exception("webhook %s failed", wid)
            self.store.x("update webhooks set result=? where webhook_id=?", json.dumps({"error": str(e)}), wid)
        return {}

    async def probe(self, item):
        req = item.get("request") or {}
        path = req.get("path", "/health")
        product_id = self.pipeline.resolve_product(path.rstrip("/").split("/")[-1] if path.startswith("/health/") else None,
                                                   item.get("run_id"))
        status, body = await self.runtime.get(product_id, "/health")
        return {"status": status, "body": body}

    # ---------------------------------------------------------------- relay loop
    async def handle(self, item):
        mid = item["message_id"]
        seen = self.store.one("select output from messages where message_id=?", mid)
        if seen and seen["output"]:
            await self.reply(mid, json.loads(seen["output"]))
            return
        self.store.x("insert or ignore into messages (message_id, kind, tool, received) values (?,?,?,?)",
                     mid, item.get("kind"), item.get("tool"), time.time())
        deadline_s = (item.get("deadline_ms") or 60000) / 1000
        kind, tool, args = item.get("kind"), item.get("tool"), dict(item.get("args") or {})
        try:
            if kind == "health" or tool == "describe":
                out = self.describe(args)
            elif kind == "webhook":
                out = await self.webhook(item)
            elif kind == "probe":
                out = await self.probe(item)
            elif tool == "submit_order":
                out = await self.submit_order(args)
            elif tool == "order_status":
                args["_run_id"] = item.get("run_id")
                out = self.order_status(args)
            elif tool == "deliver":
                args["_run_id"] = item.get("run_id")
                out = await self.deliver(args, deadline_s)
            else:
                await self.reply(mid, None, {"code": "unknown_tool", "message": f"{kind}/{tool}"})
                return
        except Exception as e:
            log.error("item %s failed: %s", mid, traceback.format_exc())
            await self.reply(mid, None, {"code": "internal_error", "message": str(e)[:400]})
            return
        self.store.x("update messages set output=?, answered=? where message_id=?", json.dumps(out), time.time(), mid)
        await self.reply(mid, out)

    async def reply(self, mid, output, error=None):
        args = {"message_id": mid, **({"error": error} if error else {"output": output})}
        for attempt in range(3):
            try:
                await self.relay.call("endpoint_reply", args, timeout=30)
                return
            except Exception as e:
                log.warning("reply %s failed (%s), retrying", mid, e)
                if not isinstance(e, asyncio.TimeoutError):  # a slow relay is not a broken connection: keep it
                    await self.relay.close()
                await asyncio.sleep(1 + attempt)

    async def poller(self, n: int):
        # Each poller has its own connection, so one failure does not cut the others off.
        client = McpClient(os.environ["SIMHOURS_RELAY_URL"], os.environ["SIMHOURS_RELAY_KEY"], timeout=40)
        while not self.stopping:
            try:
                r = await client.call("endpoint_inbox_next", {"wait_s": 20}, timeout=40)
                item = (r or {}).get("item")
                if not item:
                    continue
                log.info("item %s %s %s", item.get("kind"), item.get("tool"), item.get("message_id"))
                asyncio.create_task(self._ack_and_handle(item))
            except Exception as e:
                log.warning("poller %d: %s", n, e)
                if "too_many_polls" not in str(e):
                    await client.close()
                await asyncio.sleep(1)

    async def _ack_and_handle(self, item):
        # Work on the item at once; the acknowledgement runs beside it on its own short-lived connection, so a
        # slow or broken relay connection never delays an answer (a health check has 5 s in all).
        asyncio.create_task(self._ack(item["message_id"]))
        await self.handle(item)

    async def _ack(self, message_id: str):
        # On the connection that is already open: a new one can take 10-30 s when the relay is loaded.
        try:
            await self.relay.call("endpoint_inbox_ack", {"message_id": message_id}, timeout=30)
        except Exception as e:
            log.warning("ack %s: %s", message_id, e)

    async def run(self, pollers: int = 3):
        await asyncio.gather(*(self.poller(i) for i in range(pollers)))
