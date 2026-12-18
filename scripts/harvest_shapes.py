"""Record the shape of each service tool's answer from a run's debrief, with every value replaced, so
builders and the examiner see true field names and types but no live case. Writes harness/shapes.json.
Usage: python scripts/harvest_shapes.py <debrief.json>"""
import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "templates" / "app"))
from runtime.world import normalize  # noqa: E402

KEEP = {"status", "channel", "error", "ok", "line_id", "kind", "tz", "allergens"}
DAY = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


def mask(v, key=""):
    if isinstance(v, dict):
        return {(k if not (k.startswith(("TK-", "HO-"))) else "EX-1"): mask(x, k) for k, x in v.items()}
    if isinstance(v, list):
        return [mask(x, key) for x in v[:2]]
    if isinstance(v, bool) or v is None or key in KEEP:
        return v
    if isinstance(v, int):
        return 0 if v == 0 else (12300 if v >= 100 else 1)
    if isinstance(v, str):
        if re.fullmatch(r"\d+\.\d{2}", v):  # money written as text keeps its form: "12.50"
            return "12.50"
        if re.fullmatch(r"[a-z]{3} \d\d:\d\d", v):  # a weekday and time, such as "thu 18:00"
            return v
        if v == "":
            return ""
        if v[:4].isdigit() and v[4:5] == "-":
            return "2026-01-15T10:00:00-05:00" if "T" in v else "2026-01-10"
        return "customer@example.com" if "@" in v else f"<{key or 'text'}>"
    return v


def signature(v):
    if isinstance(v, dict):
        return {k: signature(x) for k, x in sorted(v.items())}
    return [signature(x) for x in v[:1]] if isinstance(v, list) else type(v).__name__


out = {}
for s in json.load(open(sys.argv[1]))["steps"]:
    t = s.get("tool")
    if not isinstance(t, dict) or s.get("type") != "service.called":
        continue
    res = t.get("result")
    entry = out.setdefault(t["tool"], {"answers": [], "errors": []})
    if t.get("status") == "ok":
        m = mask(normalize(t["tool"], res))
        if len(entry["answers"]) < 4 and signature(m) not in [signature(a) for a in entry["answers"]]:
            entry["answers"].append(m)
    elif isinstance(res, dict) and res.get("error") and res["error"] not in entry["errors"]:
        entry["errors"].append(res["error"])
path = ROOT / "harness" / "shapes.json"
known = json.loads(path.read_text()) if path.exists() else {}
for tool, entry in out.items():  # add to what earlier runs recorded; never forget a shape
    k = known.setdefault(tool, {"answers": [], "errors": []})
    k["answers"] += [a for a in entry["answers"] if signature(a) not in [signature(b) for b in k["answers"]]][:6 - len(k["answers"])]
    k["errors"] += [e for e in entry["errors"] if e not in k["errors"]]
path.write_text(json.dumps(known, indent=1))
print({k: (len(v["answers"]), v["errors"]) for k, v in out.items()})
