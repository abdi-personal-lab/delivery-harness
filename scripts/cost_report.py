"""What a build would have cost on the API. Reads ledger/*.jsonl; every figure is a sum of ledger rows.
Usage: python scripts/cost_report.py [run id or order id fragment]"""
import json
import sys
from collections import defaultdict
from pathlib import Path

want = sys.argv[1] if len(sys.argv) > 1 else ""
rows = [json.loads(l) for f in sorted((Path(__file__).resolve().parent.parent / "ledger").glob("*.jsonl")) for l in open(f)]
rows = [r for r in rows if want in f"{r.get('order_id', '')} {r.get('run_id', '')}" and (r.get("tokens_in") or r.get("tokens_out"))]


def table(title, key):
    g = defaultdict(lambda: [0] * 5 + [0.0, 0.0, 0.0])
    for r in rows:
        t, cached, write = r.get("tokens_in") or 0, r.get("cached") or 0, r.get("cache_write") or 0
        for k in (key(r), "TOTAL"):
            for i, v in enumerate((1, t - cached - write, write, cached, r.get("tokens_out") or 0)):
                g[k][i] += v
            g[k][5] += r.get("api_cost_usd") or r.get("cost_usd") or 0
            g[k][6] += r.get("cost_usd") or 0
            g[k][7] += r.get("seconds") or 0
    print(f"\n{title}\n{'':34}{'calls':>6}{'new input':>11}{'cache write':>13}{'cache read':>12}{'output':>9}{'API price':>11}{'billed':>9}{'minutes':>9}")
    for k, v in sorted(g.items(), key=lambda x: (x[0] == "TOTAL", -x[1][5])):
        print(f"{k[:33]:34}{v[0]:>6}{v[1]:>11,}{v[2]:>13,}{v[3]:>12,}{v[4]:>9,}{v[5]:>10.4f}${v[6]:>8.4f}${v[7] / 60:>8.1f}")


table("By stage", lambda r: r["stage"].split(":")[0] + (" (" + r["stage"].split(":")[1] + ")" if ":" in r["stage"] else ""))
table("By model", lambda r: (r.get("model") or "").split("/")[-1])
missing = [r for r in rows if "not reported" in str(r.get("outcome"))]
if missing:
    print(f"\n{len(missing)} call(s) timed out before reporting their tokens: the true API price is higher.")
