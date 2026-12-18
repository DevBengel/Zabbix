import unittest
from unittest.mock import Mock, patch
from oauth import validate_redirect, authorization_url, TokenManager, OAuthError
from urllib.parse import urlsplit, parse_qs
from app import Demo
from oauth_demo import run

class PrepTests(unittest.TestCase):
    def test_https_callback_exact_exchange(self):
        uri="https://example.ngrok-free.app/oauth/callback"
        self.assertEqual(parse_qs(urlsplit(authorization_url("id","analytics:read_all","state",uri)).query)["redirect_uri"],[uri])
        ex=Mock(return_value={"access_token":"a","refresh_token":"r","expires_in":300})
        TokenManager("id","secret",exchange=ex,redirect_uri=uri).exchange_code("code")
        self.assertEqual(ex.call_args.args[0]["redirect_uri"],uri)

    def test_invalid_callbacks(self):
        for uri in ("http://example.org/oauth/callback","https://example.org/wrong","https://user:pass@example.org/oauth/callback","http://localhost:9000/oauth/callback","https://example.org/oauth/callback?x=1"):
            with self.assertRaises(OAuthError):validate_redirect(uri)

    def test_events_no_polling(self):
        c={"mock_zabbix_port":0,"zabbix_technical_host":"Webex Meetings","site_url":"","demo_interval_seconds":1,"live_interval_seconds":65,"poor_quality_warning_percent":5}
        d=Demo(c,"events")
        try:
            with patch("webex_api.live_monitoring") as api, patch.object(d,"send") as send:
                d.poll()
                api.assert_not_called()
                send.assert_not_called()
        finally:d.mock.server_close()

    def test_offline_oauth(self):
        run()
