"""Owned test worker. Simulates a stuck network without any sockets."""
import base64
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_data import index_bytes, zip_bytes

request = json.loads(sys.stdin.readline())
scenario = request.get("scenario", "slow")
if scenario == 'crash':
    sys.exit(3)
if scenario in ("data", "zip"):
    content = zip_bytes() if scenario == "zip" else index_bytes()
    print(json.dumps({"state": "cached", "content": base64.b64encode(content).decode(),
                      "refreshed": time.time(), "stale": True}), flush=True)
time.sleep(0.6 if scenario != "hang" else 60)
if scenario == "zip":
    print(json.dumps({"state": "updated", "content": base64.b64encode(content).decode(),
                      "refreshed": time.time()}), flush=True)
else:
    print(json.dumps({"state": "failed", "has_cache": scenario == "data", "error": "simulated timeout"}), flush=True)
