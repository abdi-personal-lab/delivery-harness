"""What app code gets: ctx.world (the services), ctx.state (shared state), ctx.llm (judgement),
ctx.mold (the rules), ctx.version, ctx.log."""
import json
import logging
import os
from pathlib import Path

from runtime.llm import Llm
from runtime.state import State
from runtime.world import World


class Context:
    def __init__(self, world=None, state=None, llm=None):
        self.world = world or World()
        self.state = state or State()
        self.llm = llm or Llm()
        root = Path(__file__).resolve().parent.parent
        p = root / "mold" / "mold.json"
        self.mold = json.loads(p.read_text()) if p.exists() else {}
        self.version = os.environ.get("APP_VERSION", "dev")
        self.log = logging.getLogger("app")
