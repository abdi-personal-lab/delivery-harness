"""Call the practice copy of the services through the harness's local proxy (no token here).
Usage: python worldctl.py <tool> '<json args>'     python worldctl.py --list"""
import json
import os
import sys
import urllib.request

url = os.environ.get("WORLD_PROXY", "http://127.0.0.1:0")
if len(sys.argv) > 1 and sys.argv[1] == "--list":
    body = {"list": True}
else:
    body = {"tool": sys.argv[1], "args": json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}}
req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=60).read().decode())
