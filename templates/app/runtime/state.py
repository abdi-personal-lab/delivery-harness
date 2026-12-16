"""Shared app state in SQLite. Every version of the product opens the same file, so a key claimed by
one version is claimed for all of them."""
import json
import os
import sqlite3
import threading
import time


class State:
    def __init__(self, path: str | None = None):
        path = path or os.environ.get("STATE_DB", "app-state.db")
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=30)
        self.db.execute("pragma journal_mode=wal")
        self.db.execute("create table if not exists kv (k text primary key, v text, t real)")
        self.lock = threading.Lock()

    def get(self, key: str, default=None):
        with self.lock:
            row = self.db.execute("select v from kv where k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key: str, value) -> None:
        with self.lock:
            self.db.execute("insert or replace into kv values (?,?,?)", (key, json.dumps(value), time.time()))

    def claim(self, key: str, value=True) -> bool:
        """True the first time a key is claimed, False on every later call (any version)."""
        with self.lock:
            cur = self.db.execute("insert or ignore into kv values (?,?,?)", (key, json.dumps(value), time.time()))
        return cur.rowcount == 1

    def keys(self, prefix: str) -> list[str]:
        with self.lock:
            return [r[0] for r in self.db.execute("select k from kv where k like ?", (prefix + "%",))]
