import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from env_store import EnvStore, read_env
from oauth import TokenManager, login

def pair(access, refresh, expiry=300):
    return {"access_token": access, "refresh_token": refresh,
            "expires_in": expiry, "refresh_token_expires_in": 5000}

class EnvTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / ".env"

    def test_roundtrip_and_permissions(self):
        self.path.write_text("KEEP_ME=hello\nWEBEX_CLIENT_ID=abc\n")
        store = EnvStore(self.path)
        store.acquire()
        try:
            store.update({"WEBEX_ACCESS_TOKEN":'abc#=" xyz',"WEBEX_REFRESH_TOKEN":"secret"})
            self.assertEqual(read_env(self.path)["KEEP_ME"],"hello")
            self.assertEqual(read_env(self.path)["WEBEX_ACCESS_TOKEN"],'abc#=" xyz')
            if os.name == "posix": self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        finally: store.close()

    def test_lock(self):
        a,b = EnvStore(self.path),EnvStore(self.path)
        a.acquire()
        try:
            with self.assertRaises(RuntimeError): b.acquire()
        finally: a.close()
        b.acquire()
        b.close()

    def test_restart_and_rotation(self):
        clock=Mock(return_value=1000)
        first = EnvStore(self.path)
        first.acquire()
        try:
            m=TokenManager("client","secret",Mock(return_value=pair("a1","r1")),clock,first)
            m.exchange_code("code")
            self.assertEqual(read_env(self.path)["WEBEX_REFRESH_TOKEN"],"r1")
        finally: first.close()
        second=EnvStore(self.path)
        second.acquire()
        try:
            exchange=Mock(return_value=pair("a2","r2"))
            m=TokenManager("client","secret",exchange,clock,second)
            self.assertTrue(m.restore(second.read()))
            self.assertEqual(m.get_token(),"a1")
            exchange.assert_not_called()
            clock.return_value=1301
            self.assertEqual(m.get_token(),"a2")
            self.assertEqual(exchange.call_args.args[0]["refresh_token"],"r1")
            saved=second.read()
            self.assertEqual(saved["WEBEX_REFRESH_TOKEN"],"r2")
            self.assertEqual(saved["WEBEX_ACCESS_TOKEN"],"a2")
            self.assertEqual(float(saved["WEBEX_ACCESS_TOKEN_EXPIRES_AT"]),1601)
        finally: second.close()

    def test_changed_scopes_not_reused(self):
        store=EnvStore(self.path)
        store.acquire()
        try:
            m=TokenManager("id","secret",Mock(return_value=pair("a1","r1")),store=store)
            m.exchange_code("code")
            new=TokenManager("id","secret",scopes="analytics:read_all spark-admin:devices_read")
            self.assertFalse(new.restore(store.read()))
        finally: store.close()

    def test_write_failure_is_not_silently_ignored(self):
        store=EnvStore(self.path)
        store.acquire()
        try:
            m=TokenManager("id","secret",Mock(return_value=pair("a1","r1")),store=store)
            with patch.object(store,"update",side_effect=RuntimeError("write failed")):
                with self.assertRaises(RuntimeError):m.exchange_code("code")
                with self.assertRaises(RuntimeError):m.get_token()
            self.assertEqual(m.get_token(),"a1")
            self.assertEqual(store.read()["WEBEX_REFRESH_TOKEN"],"r1")
        finally:store.close()

    def test_duplicate_keys_rejected(self):
        self.path.write_text("X=1\nX=2\n")
        with self.assertRaises(ValueError):read_env(self.path)
