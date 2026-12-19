"""Export the evidence for the submission from the harness's own records.

Writes deliveries/<product>.jsonl from state/harness.db and prints the RESULTS.md tables
from ledger/*.jsonl. Every figure printed is a sum or count of ledger rows or database rows.
Usage: python scripts/export_evidence.py > /tmp/figures.md
"""
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNS = {  # Sim Hours runs this harness served; practice rows without a run are left out
    "01a279ef-1be7-714a-ad9d-a138e88c0674": "Halden attempt 1",
    "01a27e51-74a0-76a0-bfaf-ec3aa6402b49": "Contract check 1",
    "01a27e79-8fc0-718d-8268-13cb8166846a": "Halden attempt 2",
    "01a27ea3-ef8b-75c2-b0b8-923222e7c291": "Halden attempt 3",
    "01a27f89-57fa-76e3-bd98-4035979c4b57": "Halden (test account)",
    "01a2842c-508b-750d-a391-755f4b13eaa0": "Contract check 2",
    "01a288bd-93c7-76e6-a2f5-f7080afadfed": "Contract check 3",
    "01a288df-b5a0-75a9-a75c-cdd0439b0a1e": "Larkspur attempt 1",
    "01a28a0d-a3da-7370-b25a-1a7f2fa04029": "Larkspur attempt 2",
}


def ledger():
    return [json.loads(line) for f in sorted((ROOT / "ledger").glob("*.jsonl")) for line in open(f)]


def export_deliveries():
    db = sqlite3.connect(ROOT / "state" / "harness.db")
    out = ROOT / "deliveries"
    out.mkdir(exist_ok=True)
    rows = db.execute(
        "select product_id, run_id, request_id, kind, virtual_now, status, served_by_version, summary,"
        " received, answered from deliveries where run_id != '' order by product_id, received").fetchall()
    by_product = defaultdict(list)
    for p, run, rid, kind, vnow, status, version, summary, rec, ans in rows:
        by_product[p].append({
            "run_id": run, "request_id": rid, "kind": kind, "virtual_now": vnow, "status": status,
            "served_by_version": version, "summary": summary,
            "seconds": round(ans - rec, 1) if ans and rec else None})
    for p, items in by_product.items():
        with open(out / f"{p}.jsonl", "w") as f:
            for item in items:
                f.write(json.dumps(item) + "\n")
    return by_product


def export_world_grades():
    """Sim Hours puts the run's grade in its answer to the harness's last world call; keep it."""
    db = sqlite3.connect(ROOT / "state" / "harness.db")
    out = ROOT / "results" / "grades-from-world.jsonl"
    out.parent.mkdir(exist_ok=True)
    with open(out, "w") as f:
        for order_id, run_id, note in db.execute("select order_id, run_id, note from orders where note like '%\"grade\"%'"):
            body = json.loads(note[note.index("{"):])
            if body.get("grade"):
                f.write(json.dumps({"order_id": order_id, "run_id": run_id, "grade": body.get("grade")}) + "\n")


def money(v):
    return f"{v:.2f}"


def main():
    rows = [r for r in ledger() if r.get("run_id") in RUNS]
    deliveries = export_deliveries()
    export_world_grades()
    per_run_deliveries = defaultdict(list)
    for items in deliveries.values():
        for d in items:
            per_run_deliveries[d["run_id"]].append(d)

    print("## Per run and stage\n")
    print("| Run | Stage | Calls | Billed $ | API price $ | Minutes |")
    print("|---|---|---:|---:|---:|---:|")
    for run, name in RUNS.items():
        g = defaultdict(lambda: [0, 0.0, 0.0, 0.0])
        for r in rows:
            if r["run_id"] != run:
                continue
            stage = r["stage"].split(":")[0]
            for k in (stage, "total"):
                g[k][0] += 1
                g[k][1] += r.get("cost_usd") or 0
                g[k][2] += r.get("api_cost_usd") or r.get("cost_usd") or 0
                g[k][3] += (r.get("seconds") or 0) / 60
        for k, v in sorted(g.items(), key=lambda x: (x[0] == "total", x[0])):
            print(f"| {name} | {k} | {v[0]} | {money(v[1])} | {money(v[2])} | {v[3]:.1f} |")

    print("\n## Per order (new product and change)\n")
    print("| Run | Order | Billed $ | API price $ | Model minutes |")
    print("|---|---|---:|---:|---:|")
    for run, name in RUNS.items():
        g = defaultdict(lambda: [0.0, 0.0, 0.0])
        for r in rows:
            if r["run_id"] == run and r["stage"] != "app-read":
                o = r.get("order_id", "")
                g[o][0] += r.get("cost_usd") or 0
                g[o][1] += r.get("api_cost_usd") or r.get("cost_usd") or 0
                g[o][2] += (r.get("seconds") or 0) / 60
        for o, v in sorted(g.items()):
            print(f"| {name} | {o} | {money(v[0])} | {money(v[1])} | {v[2]:.1f} |")

    print("\n## Per delivery\n")
    print("| Run | Deliveries | Ticket reads | Read API price $ | API price per delivery $ | Mean answer seconds | Versions served |")
    print("|---|---:|---:|---:|---:|---:|---|")
    for run, name in RUNS.items():
        ds = per_run_deliveries.get(run, [])
        reads = [r for r in rows if r["run_id"] == run and r["stage"] == "app-read"]
        price = sum(r.get("api_cost_usd") or r.get("cost_usd") or 0 for r in reads)
        secs = [d["seconds"] for d in ds if d["seconds"] is not None]
        versions = defaultdict(int)
        for d in ds:
            versions[d["served_by_version"] or "none"] += 1
        vtext = ", ".join(f"{k}: {v}" for k, v in sorted(versions.items()))
        per = price / len(ds) if ds else 0
        mean = sum(secs) / len(secs) if secs else 0
        print(f"| {name} | {len(ds)} | {len(reads)} | {price:.4f} | {per:.4f} | {mean:.1f} | {vtext} |")

    print("\n## Routing decisions\n")
    print("| Time | Product | Decision | Reason |")
    print("|---|---|---|---|")
    for r in rows:
        if r["stage"] == "route":
            print(f"| {r['time']} | {r['product_id']} | {r.get('outcome')} | {r.get('reason', '')} |")

    print("\n## Rule coverage (test names that name a rule, plus COVERAGE.json)\n")
    print("| Product | Rules | Checks | Money-marked checks | Rules with no check |")
    print("|---|---:|---:|---:|---|")
    import re
    for d in sorted((ROOT / "checks").iterdir()):
        mold = ROOT / "molds" / d.name / "mold.json"
        if not mold.exists():
            continue
        rules = [r.get("id") for r in json.loads(mold.read_text()).get("rules", [])]
        names, marked = [], 0
        for f in d.glob("test_*.py"):
            text = f.read_text()
            names += re.findall(r"def (test_\w+)", text)
            marked += text.count("mark.money")
        covered = {"R" + x for n in names for x in re.findall(r"(?<=_)r(\d+)(?=_)", n + "_")}
        cov = d / "COVERAGE.json"
        if cov.exists():
            covered |= set(json.loads(cov.read_text()))
        missing = [r for r in rules if r not in covered]
        print(f"| {d.name} | {len(rules)} | {len(names)} | {marked} | {', '.join(missing) or 'none'} |")


if __name__ == "__main__":
    main()
