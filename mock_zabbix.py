"""Local Zabbix trapper simulation. Stores bounded in-memory metric history."""
import socketserver
import threading
import time
from collections import defaultdict, deque
from zabbix_sender import receive, transmit


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.latest = {}
        self.history = defaultdict(lambda: deque(maxlen=240))
        self.batches = deque(maxlen=30)

    def put(self, rows):
        with self.lock:
            for row in rows:
                key = row["key"]
                point = {"value": row["value"], "clock": row.get("clock", int(time.time()))}
                self.latest[key] = point
                self.history[key].append(point)
            self.batches.appendleft({"clock": int(time.time()), "count": len(rows),
                                     "host": rows[0]["host"], "keys": [r["key"] for r in rows]})

    def snapshot(self):
        with self.lock:
            return {"latest": dict(self.latest), "history": {k: list(v) for k, v in self.history.items()},
                    "batches": list(self.batches)}


class MockHandler(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(5)
        try:
            packet = receive(self.request)
            rows = packet.get("data", [])
            if packet.get("request") != "sender data" or not isinstance(rows, list) or not rows:
                raise ValueError("Expected sender data")
            if any(not isinstance(r, dict) or r.get("host") != self.server.technical_host
                   or r.get("key") not in self.server.allowed_keys or "value" not in r
                   or not isinstance(r["value"], str) or not isinstance(r.get("clock", 0), int)
                   for r in rows):
                transmit(self.request, {"response": "success", "info":
                         f"processed: 0; failed: {len(rows)}; total: {len(rows)}; seconds spent: 0.0001"})
                return
            self.server.store.put(rows)
            count = len(rows)
            transmit(self.request, {"response": "success", "info":
                     f"processed: {count}; failed: 0; total: {count}; seconds spent: 0.0001"})
        except (ValueError, TypeError, OSError, ConnectionError):
            return


class MockServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, port, store, technical_host, allowed_keys):
        self.store, self.technical_host, self.allowed_keys = store, technical_host, allowed_keys
        super().__init__(("127.0.0.1", port), MockHandler)
