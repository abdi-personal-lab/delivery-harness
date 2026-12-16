"""The app's HTTP server (loopback only). The harness forwards deliveries and webhooks here.

POST /deliver  {product_id, request_id, kind, virtual_now, payload} -> {status, summary}
POST /webhook  {webhook_id, type, timestamp, data}                  -> {ok}
GET  /health                                                         -> {ok, version}
"""
import logging
import os
import traceback

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from runtime.context import Context

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
ctx = Context()


async def deliver(request: Request):
    from app import handlers
    d = await request.json()
    try:
        out = await handlers.handle_delivery(ctx, d)
    except Exception:
        logging.error("delivery %s failed: %s", d.get("request_id"), traceback.format_exc())
        out = {"status": "deferred", "summary": "accepted; an internal error was logged for staff"}
    return JSONResponse(out)


async def webhook(request: Request):
    from app import handlers
    e = await request.json()
    try:
        await handlers.handle_webhook(ctx, e)
    except Exception:
        logging.error("webhook %s failed: %s", e.get("webhook_id"), traceback.format_exc())
    return JSONResponse({"ok": True})


async def health(_request: Request):
    return JSONResponse({"ok": True, "version": os.environ.get("APP_VERSION", "dev"),
                         "product_id": os.environ.get("APP_PRODUCT_ID", "")})


app = Starlette(routes=[Route("/deliver", deliver, methods=["POST"]),
                        Route("/webhook", webhook, methods=["POST"]),
                        Route("/health", health, methods=["GET"])])

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8100")), log_level="warning")
