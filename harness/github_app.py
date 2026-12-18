"""The harness's own GitHub identity: a GitHub App installed on one organization.

Config (.env): GITHUB_APP_ID, GITHUB_APP_ORG; key file secrets/github-app.pem."""
import os
import subprocess
import time
from pathlib import Path

import httpx
import jwt

ROOT = Path(__file__).resolve().parent.parent
KEY = ROOT / "secrets" / "github-app.pem"
API = "https://api.github.com"
_token = {"value": None, "exp": 0}


def configured() -> bool:
    return bool(os.environ.get("GITHUB_APP_ID") and os.environ.get("GITHUB_APP_ORG") and KEY.exists())


def _jwt() -> str:
    now = int(time.time())
    return jwt.encode({"iat": now - 60, "exp": now + 540, "iss": os.environ["GITHUB_APP_ID"]},
                      KEY.read_text(), algorithm="RS256")


def token() -> str:
    if _token["value"] and _token["exp"] > time.time() + 120:
        return _token["value"]
    h = {"Authorization": f"Bearer {_jwt()}", "Accept": "application/vnd.github+json"}
    inst = httpx.get(f"{API}/orgs/{os.environ['GITHUB_APP_ORG']}/installation", headers=h, timeout=20)
    inst.raise_for_status()
    r = httpx.post(f"{API}/app/installations/{inst.json()['id']}/access_tokens", headers=h, timeout=20)
    r.raise_for_status()
    _token["value"] = r.json()["token"]
    _token["exp"] = time.time() + 3300
    return _token["value"]


def _h():
    return {"Authorization": f"token {token()}", "Accept": "application/vnd.github+json"}


def create_repo(name: str, description: str, private: bool | None = None) -> tuple[str, str]:
    org = os.environ["GITHUB_APP_ORG"]
    if private is None:
        private = os.environ.get("GITHUB_REPOS_PRIVATE", "1") == "1"
    r = httpx.post(f"{API}/orgs/{org}/repos", headers=_h(), timeout=30,
                   json={"name": name, "description": description[:300], "private": private, "has_issues": True})
    if r.status_code == 422 and "already exists" in r.text:
        r = httpx.get(f"{API}/repos/{org}/{name}", headers=_h(), timeout=20)
    r.raise_for_status()
    d = r.json()
    return d["full_name"], d["html_url"]


def create_issue(full_name: str, title: str, body: str) -> int:
    r = httpx.post(f"{API}/repos/{full_name}/issues", headers=_h(), timeout=30, json={"title": title, "body": body[:60000]})
    r.raise_for_status()
    return r.json()["number"]


def close_issue(full_name: str, number: int, comment: str = ""):
    if comment:
        httpx.post(f"{API}/repos/{full_name}/issues/{number}/comments", headers=_h(), timeout=30, json={"body": comment})
    httpx.patch(f"{API}/repos/{full_name}/issues/{number}", headers=_h(), timeout=30, json={"state": "closed"})


def push(repo: Path, full_name: str, branch: str = "main"):
    url = f"https://x-access-token:{token()}@github.com/{full_name}.git"
    r = subprocess.run(["git", "push", "-q", url, f"HEAD:{branch}"], cwd=repo, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr.replace(token(), "***")[:500])
