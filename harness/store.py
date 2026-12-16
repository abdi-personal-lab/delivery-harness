"""Harness state in one SQLite file: orders, deliveries (one result per request id), relay messages,
webhooks, and the ledger. Every write is committed at once, so a restart loses nothing it answered."""
import json
import sqlite3
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "state" / "harness.db"

SCHEMA = """
create table if not exists orders (
  order_id text primary key, run_id text, kind text, product_id text, state text, stage text,
  note text, release text, request_text text, client_name text, world text, virtual_now text,
  model_gateway text, created real, updated real);
create table if not exists deliveries (
  request_id text primary key, product_id text, kind text, virtual_now text, payload text,
  status text, served_by_version text, summary text, result text, received real, answered real,
  run_id text);
create table if not exists messages (
  message_id text primary key, kind text, tool text, output text, received real, answered real);
create table if not exists webhooks (
  webhook_id text primary key, type text, body text, version text, result text, received real);
create table if not exists products (
  product_id text primary key, run_id text, order_id text, repo text, live_version text,
  data text);
create table if not exists releases (
  product_id text, version text, commit_sha text, order_id text, run_id text, created real,
  port integer, state text, primary key (product_id, version));
"""


def scoped(key: str, run_id: str | None) -> str:
    """Sim Hours reuses order and request ids in every run, so the harness keys them by run."""
    return f"{key}@{run_id[-12:]}" if run_id else key


def raw(key: str) -> str:
    return key.rsplit("@", 1)[0]


class Store:
    def __init__(self, path: Path = DB_PATH):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("pragma journal_mode=wal")
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def q(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def one(self, sql, *args):
        rows = self.q(sql, *args)
        return dict(rows[0]) if rows else None

    def x(self, sql, *args) -> int:
        with self.lock:
            return self.db.execute(sql, args).rowcount

    # --- orders
    def order(self, order_id):
        return self.one("select * from orders where order_id=?", order_id)

    def set_order(self, order_id, **kw):
        kw["updated"] = time.time()
        cols = ", ".join(f"{k}=?" for k in kw)
        self.x(f"update orders set {cols} where order_id=?", *kw.values(), order_id)

    # --- products and releases
    def product(self, product_id):
        p = self.one("select * from products where product_id=?", product_id)
        if p:
            p["data"] = json.loads(p["data"] or "{}")
        return p

    def put_product(self, product_id, **kw):
        if "data" in kw:
            kw["data"] = json.dumps(kw["data"])
        if not self.product(product_id):
            self.x("insert into products (product_id) values (?)", product_id)
        cols = ", ".join(f"{k}=?" for k in kw)
        if kw:
            self.x(f"update products set {cols} where product_id=?", *kw.values(), product_id)
