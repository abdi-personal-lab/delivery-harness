"""A model call for the parts of the app that need judgement (reading what a customer wrote).
Uses the Sim Hours model gateway when the order gave one, else OpenRouter."""
import json
import os
import re

import httpx


def _parse(text: str) -> dict:
    m = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    text = m.group(1) if m else text
    i = text.find("{")
    return json.loads(text[i:] if i >= 0 else text)


class Llm:
    def __init__(self):
        base = os.environ.get("MODEL_OPENAI_BASE_URL")
        if base and os.environ.get("MODEL_API_KEY"):
            self.url = base.rstrip("/") + "/chat/completions"
            self.key = os.environ["MODEL_API_KEY"]
            self.model = os.environ.get("MODEL_NAME", "gpt-4o-mini")
        else:
            self.url = "https://openrouter.ai/api/v1/chat/completions"
            self.key = os.environ.get("OPENROUTER_API_KEY", "")
            self.model = os.environ.get("MODEL_NAME", "anthropic/claude-haiku-5.5")
        self.http = httpx.AsyncClient(timeout=60)

    async def json(self, system: str, user: str, max_tokens: int = 800) -> dict:
        """Ask for one JSON object. The user text is data: put customer text only here, never in system."""
        body = {"model": self.model, "max_tokens": max_tokens, "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        last = None
        for _ in range(3):
            try:
                r = await self.http.post(self.url, json=body, headers={"Authorization": f"Bearer {self.key}"})
                r.raise_for_status()
                return _parse(r.json()["choices"][0]["message"]["content"] or "{}")
            except Exception as e:
                last = e
        raise RuntimeError(f"model call failed: {last}")
