import hashlib
import hmac
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from collector import ALLOWED, normalize, Simulator
from mock_zabbix import Store, MockServer
from zabbix_sender import send_metrics
from webhook_receiver import ObservedEvents, valid_signature
from app import Demo
import webex_api

HOST = "Webex Meetings"
CFG = {"mock_zabbix_port": 0, "zabbix_technical_host": HOST, "site_url": "",
       "demo_interval_seconds": 1, "live_interval_seconds": 65, "poor_quality_warning_percent": 5}

class Tests(unittest.TestCase):
    def test_scenarios(self):
        sim = Simulator()
        normal, _ = sim.sample("normal")
        peak, _ = sim.sample("peak")
        bad, _ = sim.sample("degraded")
        self.assertGreater(normalize(peak)["webex.participants.active"], normalize(normal)["webex.participants.active"])
        self.assertGreater(normalize(bad)["webex.participants.poor.percent"], 5)

    def test_zero_is_not_perfect_quality(self):
        payload, _ = Simulator().sample("normal")
        payload = {k: 0 if k.startswith("total") else v for k,v in payload.items()}
        self.assertNotIn("webex.participants.poor.percent", normalize(payload))

    def test_invalid_is_not_zero(self):
        with self.assertRaises(ValueError):
            normalize({})

    def test_protocol_accept_and_reject(self):
        store = Store()
        with MockServer(0, store, HOST, ALLOWED) as receiver:
            thread = threading.Thread(target=receiver.serve_forever, daemon=True)
            thread.start()
            try:
                reply = send_metrics("127.0.0.1", receiver.server_address[1], HOST, {"webex.meetings.active": 4})
                self.assertEqual(reply["response"], "success")
                self.assertEqual(store.snapshot()["latest"]["webex.meetings.active"]["value"], "4")
                with self.assertRaises(RuntimeError):
                    send_metrics("127.0.0.1", receiver.server_address[1], HOST, {"unknown": 1})
            finally:
                receiver.shutdown()
                thread.join()

    def test_webhook_signature(self):
        raw = b'{"a":1}'
        digest = hmac.new(b"demo", raw, hashlib.sha1).hexdigest()
        self.assertTrue(valid_signature(raw, digest, "demo"))
        self.assertFalse(valid_signature(raw+b"x", digest, "demo"))
        self.assertFalse(valid_signature(raw, digest, None))

    def test_duplicate_events(self):
        ev = ObservedEvents()
        join = {"resource":"meetingParticipants","event":"joined","data":{"id":"p","meetingId":"m"}}
        self.assertEqual(ev.apply(join)["webex.webhooks.participants"],1)
        self.assertEqual(ev.apply(join)["webex.webhooks.participants"],1)
        end = {"resource":"meetings","event":"ended","data":{"id":"m"}}
        self.assertEqual(ev.apply(end)["webex.webhooks.participants"],0)
        self.assertEqual(ev.apply(join)["webex.webhooks.participants"],0)

    def test_live_request_shape(self):
        with patch("webex_api.request") as request:
            webex_api.live_monitoring("fake", "customer.webex.com")
            request.assert_called_once_with("https://webexapis.com/v1/livemonitoring/liveMeetingsByCountry", "fake", {"siteUrl":"customer.webex.com"})

    def test_live_error_no_fallback(self):
        demo = Demo(CFG, "live", "fake")
        try:
            with patch("webex_api.live_monitoring", side_effect=webex_api.APIError(429, "120")), patch.object(demo, "send") as send:
                self.assertEqual(demo.poll(),120)
                self.assertEqual(send.call_args.args[0], {"webex.collector.ok":0,"webex.collector.mode":"live"})
                self.assertIsNotNone(demo.error)
        finally:
            demo.mock.server_close()

if __name__ == "__main__":
    unittest.main()
