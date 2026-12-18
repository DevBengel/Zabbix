"""Inject signed synthetic webhook events into the loopback receiver."""
from env_store import setting
import hashlib
import hmac
import json
import os
from pathlib import Path
import time
import urllib.request

secret = setting("WEBEX_WEBHOOK_SECRET")
if not secret:
    raise SystemExit("Set WEBEX_WEBHOOK_SECRET in both terminals")
port = json.loads((Path(__file__).parent / "config.json").read_text()).get("webhook_port",8766)
url = f"http://127.0.0.1:{port}/webhook"
events = [
    ("meetings","started",{"id":"demo-meeting-1"}),
    ("meetingParticipants","joined",{"id":"demo-p1","meetingId":"demo-meeting-1"}),
    ("meetingParticipants","joined",{"id":"demo-p2","meetingId":"demo-meeting-1"}),
    ("meetingParticipants","left",{"id":"demo-p1","meetingId":"demo-meeting-1"}),
    ("meetings","ended",{"id":"demo-meeting-1"}),
]
for resource, action, data in events:
    body = json.dumps({"resource":resource,"event":action,"data":data}).encode()
    signature = hmac.new(secret.encode(),body,hashlib.sha1).hexdigest()
    request = urllib.request.Request(url, data=body,headers={"Content-Type":"application/json","X-Spark-Signature":signature})
    with urllib.request.urlopen(request,timeout=5) as response:
        print(resource, action, response.status)
    time.sleep(3)
