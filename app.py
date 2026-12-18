"""Start the workspace-local monitoring demo. No pip dependencies."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import webex_api
import oauth
from env_store import setting
from collector import ALLOWED, normalize, Simulator
from mock_zabbix import Store, MockServer
from zabbix_sender import send_metrics
from webhook_receiver import ObservedEvents, valid_signature

ROOT = Path(__file__).resolve().parent


class Demo:
    def __init__(self, config, mode, token=None):
        self.config, self.mode, self.token = config, mode, token
        self.store = Store()
        self.sim = Simulator()
        self.events = ObservedEvents()
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.scenario = "normal"
        self.locations = []
        self.error = None
        self.peak = 0
        self.day = None
        self.webhook_secret = setting("WEBEX_WEBHOOK_SECRET")
        self.event_send_lock = threading.Lock()
        self.mock = MockServer(config["mock_zabbix_port"], self.store,
                               config["zabbix_technical_host"], ALLOWED)

    def send(self, metrics):
        return send_metrics("127.0.0.1", self.mock.server_address[1],
                            self.config["zabbix_technical_host"], metrics)

    def poll(self):
        delay = self.config["demo_interval_seconds"] if self.mode == "demo" else max(65, self.config["live_interval_seconds"])
        try:
            if self.mode == "events":
                return delay
            if self.mode == "demo":
                with self.lock:
                    scenario = self.scenario
                data, extras = self.sim.sample(scenario)
            else:
                current_token = self.token.get_token() if isinstance(self.token, oauth.TokenManager) else self.token
                data, extras = webex_api.live_monitoring(current_token, self.config["site_url"]), {}
            metrics = normalize(data)
            day = datetime.now().date()
            peak = max(self.peak if day == self.day else 0, metrics["webex.participants.active"])
            metrics.update(extras)
            metrics.update({"webex.participants.peak": peak, "webex.collector.mode": self.mode,
                            "webex.collector.last.success": int(time.time()), "webex.collector.ok": 1})
            self.send(metrics)
            with self.lock:
                self.peak, self.day = peak, day
                self.locations = data.get("locations", [])
                self.error = None
            # The live path only forwards documented live classification counts.
        except (ValueError, KeyError, OSError, RuntimeError) as exc:
            with self.lock:
                self.error = str(exc)
            print("Collector error:", exc, flush=True)
            try:
                self.send({"webex.collector.ok": 0, "webex.collector.mode": self.mode})
            except (OSError, RuntimeError, ValueError):
                pass
            if isinstance(exc, webex_api.APIError) and exc.code == 401 and isinstance(self.token, oauth.TokenManager):
                # Refresh on the *next* poll; no immediate extra live request.
                self.token.invalidate_access()
            if isinstance(exc, webex_api.APIError) and exc.code == 429:
                try:
                    delay = max(delay, int(exc.retry_after or 65))
                except ValueError:
                    delay = max(delay, 120)
        return delay

    def run(self):
        while not self.stop.is_set():
            self.stop.wait(self.poll())

    def snapshot(self):
        result = self.store.snapshot()
        with self.lock:
            result.update({"mode": self.mode, "scenario": self.scenario, "locations": self.locations,
                           "error": self.error, "interval": self.config["demo_interval_seconds"] if self.mode == "demo" else max(65, self.config["live_interval_seconds"]),
                           "warning_threshold": self.config["poor_quality_warning_percent"],
                           "webhook_enabled": bool(self.webhook_secret)})
        return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def reply(self, body, status=200, content_type="application/json; charset=utf-8"):
        payload = json.dumps(body, ensure_ascii=False).encode() if content_type.startswith("application/json") else body
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/":
            self.reply((ROOT / "static" / "dashboard.html").read_bytes(), content_type="text/html; charset=utf-8")
        elif self.path == "/api/state":
            self.reply(self.server.demo.snapshot())
        else:
            self.reply({"error": "Not found"}, 404)

    def do_POST(self):
        if self.path != "/api/scenario":
            self.reply({"error":"Not found"},404)
            return
        demo = self.server.demo
        if demo.mode != "demo":
            self.reply({"error":"Scenario switching only in demo mode"},403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 100_000 or self.headers.get_content_type() != "application/json":
                raise ValueError("Invalid JSON body")
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict) or body.get("scenario") not in {"normal","peak","degraded"}:
                raise ValueError("Unknown scenario")
            with demo.lock:
                demo.scenario = body["scenario"]
            self.reply({"ok":True,"scenario":demo.scenario})
        except (ValueError, OSError):
            self.reply({"error":"Invalid scenario request"},400)


class WebhookHandler(Handler):
    """Dedicated public-tunnel target; no dashboard, metrics or control routes."""
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def do_GET(self):
        self.reply({"error":"Not found"},404)

    def do_POST(self):
        if self.path != "/webhook":
            self.reply({"error":"Not found"},404)
            return
        demo = self.server.demo
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0 < size <= 100_000:
                raise ValueError("Invalid body length")
            raw = self.rfile.read(size)
            if not valid_signature(raw,self.headers.get("X-Spark-Signature"),demo.webhook_secret):
                self.reply({"error":"Signature verification failed"},403)
                return
            body = json.loads(raw)
            if not isinstance(body,dict):
                raise ValueError("JSON object required")
            with demo.event_send_lock:
                demo.send(demo.events.apply(body))
            self.reply({"ok":True})
        except (ValueError, TypeError):
            self.reply({"error":"Invalid event"},400)
        except (OSError, RuntimeError):
            self.reply({"error":"Receiver unavailable"},503)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["demo", "live", "events"], default="demo")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    parser.add_argument("--auth", choices=["token", "oauth"], default="token", help="Live mode authentication")
    parser.add_argument("--reauthorize", action="store_true", help="Ignore stored OAuth token pair")
    parser.add_argument("--force-refresh", action="store_true", help="OAuth: demonstrate token refresh before starting live polling")
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    token = setting("WEBEX_ACCESS_TOKEN")
    if args.mode != "live" and (args.auth == "oauth" or args.force_refresh or args.reauthorize):
        parser.error("OAuth requires --mode live")
    if (args.force_refresh or args.reauthorize) and args.auth != "oauth":
        parser.error("--force-refresh/--reauthorize requires --auth oauth")
    if args.mode == "live":
        if args.auth == "oauth":
            try:
                token = oauth.login(reauthorize=args.reauthorize)
                if args.force_refresh:
                    token.invalidate_access()
                    token.get_token()
            except (RuntimeError, ValueError, OSError) as exc:
                parser.exit(1, f"OAuth setup failed: {exc}\n")
        elif not token:
            parser.error("Set WEBEX_ACCESS_TOKEN in .env or use --auth oauth for live mode")
    if args.mode == "events" and not setting("WEBEX_WEBHOOK_SECRET"):
        parser.error("Set WEBEX_WEBHOOK_SECRET in .env to enable events-only mode")
    demo = Demo(config, args.mode, token)
    webhook = None
    http = None
    try:
        http = ThreadingHTTPServer(("127.0.0.1", config["dashboard_port"]), Handler)
        if demo.webhook_secret:
            webhook = ThreadingHTTPServer(("127.0.0.1",config.get("webhook_port",8766)),WebhookHandler)
            webhook.demo = demo
    except OSError:
        if http: http.server_close()
        demo.mock.server_close()
        raise
    http.demo = demo
    if webhook:
        threading.Thread(target=webhook.serve_forever,daemon=True).start()
        print(f"Dedicated webhook: http://127.0.0.1:{webhook.server_port}/webhook",flush=True)
    threading.Thread(target=demo.mock.serve_forever, daemon=True).start()
    collector_thread = threading.Thread(target=demo.run, daemon=True)
    collector_thread.start()
    print(f"Dashboard: http://127.0.0.1:{http.server_port}", flush=True)
    print(f"Mode: {args.mode.upper()} | simulated Zabbix: TCP {demo.mock.server_address[1]}", flush=True)
    try:
        http.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        demo.stop.set()
        if webhook:
            webhook.shutdown()
            webhook.server_close()
        collector_thread.join()
        http.server_close()
        demo.mock.shutdown()
        demo.mock.server_close()


if __name__ == "__main__":
    main()
