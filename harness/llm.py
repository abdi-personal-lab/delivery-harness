"""One chat call through OpenRouter, with JSON answers and a ledger row for each call."""
import asyncio
import json
import os
import re
import time

import httpx

from .ledger import ledger_row

URL = "https://openrouter.ai/api/v1/chat/completions"

MODELS = {
    "planner": "anthropic/claude-sonnet-5.5",      # discovery questions and the mold
    "examiner": "openai/gpt-6-luna-pro",           # writes the holdout checks: another provider than the builders
    "builder_cheap": "openrouter/deepseek/deepseek-v4.1-flash-1017",
    "builder_strong": os.environ.get("BUILDER_MODEL", "openrouter/anthropic/claude-sonnet-5.5"),
    "app": "anthropic/claude-haiku-5.5",           # reads customer text inside the product app
}


def _parse_json(text: str):
    text = text.strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if m:
        text = m.group(1)
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0] or [0])
    return json.loads(text[start:])


async def chat(messages, *, model: str, product_id: str = "", stage: str = "", order_id: str = "",
               json_mode: bool = True, max_tokens: int = 4000, effort: str | None = None, run_id: str = ""):
    if os.environ.get("NO_LLM") == "1":
        raise RuntimeError("NO_LLM is set: no model calls")
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "usage": {"include": True}}
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if effort:
        body["reasoning"] = {"effort": effort}
    started = time.monotonic()
    async with httpx.AsyncClient(timeout=300) as http:
        for attempt in range(3):
            r = await http.post(URL, json=body, headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
            if r.status_code < 500 and r.status_code != 429:
                break
            await asyncio.sleep(2 * (attempt + 1))
    r.raise_for_status()
    d = r.json()
    text = d["choices"][0]["message"].get("content") or ""
    u = d.get("usage") or {}
    ledger_row(product_id=product_id, stage=stage, order_id=order_id, run_id=run_id, harness="direct-llm",
               model=model, tokens_in=u.get("prompt_tokens", 0), tokens_out=u.get("completion_tokens", 0),
               cached=(u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
               cost_usd=u.get("cost", 0) or 0, seconds=round(time.monotonic() - started, 1),
               outcome="ok", commit="")
    if not json_mode:
        return text
    try:
        return _parse_json(text)
    except ValueError:
        # One repair pass on the same model.
        fix = await chat([{"role": "user", "content": "Return only valid JSON for this, nothing else:\n\n" + text[:12000]}],
                         model=model, product_id=product_id, stage=stage + ":repair", order_id=order_id,
                         max_tokens=max_tokens, run_id=run_id)
        return fix


async def balance() -> float | None:
    """What is left on the OpenRouter key, or None when it cannot be read or has no limit."""
    try:
        async with httpx.AsyncClient(timeout=10) as http:
            r = await http.get("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
            return r.json()["data"]["limit_remaining"]
    except Exception:
        return None
