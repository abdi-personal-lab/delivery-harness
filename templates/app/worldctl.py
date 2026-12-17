"""Call the practice copy of the services through the harness's local proxy (no token here).
Usage: python worldctl.py <tool> '<json args>'     python worldctl.py --list"""
import json
import os
import sys
import time
import uuid
import urllib.request

url = os.environ.get("WORLD_PROXY", "http://127.0.0.1:0")
if len(sys.argv) > 1 and sys.argv[1] == "--list":
    body = {"list": True}
else:
    body = {"tool": sys.argv[1], "args": json.loads(sys.argv[2]) if len(sys.argv) > 2 else {}}
box = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".world")
if os.path.isdir(box):  # no network here: leave the call for the harness and wait for its answer
    name = os.path.join(box, uuid.uuid4().hex)
    with open(name + ".tmp", "w") as f:
        json.dump(body, f)
    os.rename(name + ".tmp", name + ".req")
    for _ in range(600):
        if os.path.exists(name + ".res"):
            print(open(name + ".res").read())
            sys.exit(0)
        time.sleep(0.1)
    sys.exit("no answer from the practice copy")
req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
print(urllib.request.urlopen(req, timeout=60).read().decode())
