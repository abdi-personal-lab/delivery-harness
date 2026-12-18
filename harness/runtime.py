"""Deployment and the traffic channel: each released version of a product runs as its own process on
a loopback port; one pointer per product says which version is live. A switch starts the new
version, waits for its health check, moves the pointer, and lets the old version finish what it
holds before it stops. All versions of a product share one state file, so a request that was
answered by the old version is not acted on again by the new one."""
import asyncio
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from .store import ROOT, Store

PRODUCTS = ROOT / "work" / "products"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Version:
    def __init__(self, product_id: str, version: str, path: Path, port: int, proc: subprocess.Popen):
        self.product_id, self.version, self.path, self.port, self.proc = product_id, version, path, port, proc
        self.in_flight = 0

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"


class Runtime:
    def __init__(self, store: Store):
        self.store = store
        self.versions: dict[tuple[str, str], Version] = {}
        self.live: dict[str, str] = {}
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=5.0))

    def state_db(self, product_id: str) -> Path:
        return PRODUCTS / product_id / "app-state.db"

    async def start(self, product_id: str, version: str, path: Path, env: dict) -> Version:
        key = (product_id, version)
        if key in self.versions and self.versions[key].proc.poll() is None:
            return self.versions[key]
        port = free_port()
        log = open(path.parent / f"{version}.log", "ab")
        full_env = {**os.environ, **env, "PORT": str(port), "APP_VERSION": version,
                    "APP_PRODUCT_ID": product_id, "STATE_DB": str(self.state_db(product_id)),
                    "PYTHONPATH": str(path)}
        proc = subprocess.Popen([sys.executable, "-m", "runtime.server"], cwd=path, env=full_env,
                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        (path.parent / f"{version}.pid").write_text(str(proc.pid))
        v = Version(product_id, version, path, port, proc)
        self.versions[key] = v
        self.store.x("insert or replace into releases (product_id, version, port, state, created) "
                     "values (?,?,?,?,?)", product_id, version, port, "starting", time.time())
        return v

    @staticmethod
    def stop_leftover(path: Path, version: str):
        """An app started by an earlier harness process outlives it (own session). Stop it before starting again."""
        f = path.parent / f"{version}.pid"
        try:
            pid = int(f.read_text())
            if Path(f"/proc/{pid}/cwd").resolve() == path.resolve():
                os.kill(pid, 15)
        except (OSError, ValueError):
            pass

    async def healthy(self, v: Version, timeout_s: float = 60) -> bool:
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            if v.proc.poll() is not None:
                return False
            try:
                r = await self.http.get(v.url + "/health", timeout=3)
                if r.status_code == 200:
                    return True
            except httpx.HTTPError:
                pass
            await asyncio.sleep(0.5)
        return False

    async def switch(self, product_id: str, version: str):
        """Move live traffic to version (already started and healthy); stop the old one once idle."""
        old = self.live.get(product_id)
        self.live[product_id] = version
        self.store.put_product(product_id, live_version=version)
        self.store.x("update releases set state='live' where product_id=? and version=?", product_id, version)
        if old and old != version:
            asyncio.create_task(self._retire(product_id, old))

    async def _retire(self, product_id: str, version: str):
        v = self.versions.get((product_id, version))
        if not v:
            return
        end = time.monotonic() + 600
        while v.in_flight and time.monotonic() < end:
            await asyncio.sleep(1)
        # Keep it a little longer: webhooks for approvals it requested still route by product, not version.
        await asyncio.sleep(5)
        v.proc.terminate()
        self.store.x("update releases set state='retired' where product_id=? and version=?", product_id, version)

    def live_version(self, product_id: str) -> Version | None:
        ver = self.live.get(product_id)
        return self.versions.get((product_id, ver)) if ver else None

    async def forward(self, product_id: str, path: str, body: dict, timeout: float) -> tuple[str, dict]:
        v = self.live_version(product_id)
        if not v:
            raise LookupError(f"no live version of {product_id}")
        v.in_flight += 1
        try:
            r = await self.http.post(v.url + path, json=body, timeout=timeout)
            r.raise_for_status()
            return v.version, r.json()
        finally:
            v.in_flight -= 1

    async def get(self, product_id: str, path: str) -> tuple[int, dict]:
        v = self.live_version(product_id)
        if not v:
            return 503, {"status": "no live version"}
        r = await self.http.get(v.url + path, timeout=5)
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, {"text": r.text[:500]}

    def stop_all(self):
        for v in self.versions.values():
            if v.proc.poll() is None:
                v.proc.terminate()
