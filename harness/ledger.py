"""The ledger: one JSON line per stage run or model call, in ledger/<date>.jsonl.

Fields: time, run_id, order_id, product_id, stage, harness, model, tokens_in, tokens_out, cached,
cost_usd (as the provider billed it), seconds, outcome, commit."""
import json
import threading
import time
from pathlib import Path

LEDGER = Path(__file__).resolve().parent.parent / "ledger"
_lock = threading.Lock()


def ledger_row(**row) -> dict:
    row = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **row}
    LEDGER.mkdir(exist_ok=True)
    with _lock, open(LEDGER / f"{time.strftime('%Y-%m-%d', time.gmtime())}.jsonl", "a") as f:
        f.write(json.dumps(row) + "\n")
    return row
