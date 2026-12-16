"""Rebuild an order's mold from its logged interview, after a discovery bug: re-reads the policy pages,
cleans the logged answers, rewrites the mold, and records assumed data shapes from the tool
descriptions when the practice copy had no data. Usage: python scripts/rebuild_mold.py <product_id>"""
import asyncio
import json
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dotenv_min import load  # noqa: E402

load(str(ROOT / ".env"))
from harness.discovery import CONV, Discovery  # noqa: E402
from harness.llm import MODELS, chat  # noqa: E402
from harness.mcpc import McpClient  # noqa: E402

SHAPES_SYSTEM = """From the tool descriptions and input schemas, write the most likely JSON shape of each
read tool's response (field names exactly as the descriptions name them, example values that fit the
descriptions). Mark the whole answer as assumed. Return JSON {"<tool>": {"assumed": true, "example": {...}}}."""


def clean(answer: str) -> str:
    try:
        d = json.loads(answer)
    except ValueError:
        return answer
    resp = (d.get("data") or {}).get("response") if isinstance(d, dict) else None
    if isinstance(resp, dict):
        return resp.get("reply") or resp.get("answer") or resp.get("text") or json.dumps(resp)
    return answer


async def main(pid: str):
    pdir = ROOT / "work" / "products" / pid
    cp = json.loads((pdir / "checkpoint.json").read_text())
    db = sqlite3.connect(ROOT / "state" / "harness.db")
    db.row_factory = sqlite3.Row
    prod = db.execute("select * from products where product_id=?", (pid,)).fetchone()
    o = dict(db.execute("select * from orders where order_id=?", (prod["order_id"],)).fetchone())
    w = json.loads(o["world"])
    world = McpClient(w["mcp_url"], w["factory_token"])
    disc = Discovery(world, o, pid, o["run_id"])
    ctx = cp["ctx"]
    listing = await world.call("policy_list")
    ctx["policies"] = [{"id": p["id"], "page": await world.call("policy_read", {"page_id": p["id"]})}
                       for p in listing.get("pages", [])]
    log = [json.loads(l) for l in open(CONV / pid / f"{o['order_id']}.jsonl")]
    disc.qa = [{**r, "answer": clean(r["answer"])} for r in log if r.get("kind") == "qa"]
    disc._log({"kind": "rebuild", "note": "mold rebuilt from the logged interview with the policy pages re-read",
               "policies": ctx["policies"]})
    mold = await disc.write_mold(ctx)
    mold["version"] = "1.0.0"
    reads = [t for t in ctx["tools"] if re.search(r"(get|find|returns|read|list)", t["name"]) and t["name"] != "view"]
    shapes = await chat([{"role": "system", "content": SHAPES_SYSTEM}, {"role": "user", "content": json.dumps(reads)}],
                        model=MODELS["planner"], product_id=pid, stage="discovery:shapes", order_id=o["order_id"],
                        run_id=o["run_id"], max_tokens=4000)
    cp.update(ctx=ctx, mold=mold, samples={"assumed_shapes": shapes, **{k: v for k, v in cp.get("samples", {}).items()}})
    (pdir / "checkpoint.json").write_text(json.dumps(cp, indent=1))
    print("rules:", len(mold.get("rules", [])), "defaults:", len(mold.get("defaults", [])))
    for r in mold.get("rules", []):
        print("-", r.get("id"), r.get("title"), "|", (r.get("source") or {}).get("who"), "| default" if r.get("default") else "")


asyncio.run(main(sys.argv[1]))
