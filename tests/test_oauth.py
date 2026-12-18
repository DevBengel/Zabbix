import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit, parse_qs
from oauth import TokenManager, OAuthError, authorization_url, parse_callback, REDIRECT_URI
from app import Demo
import webex_api

def pair(access="access1", refresh="refresh1", expires=300):
    return {"access_token":access,"refresh_token":refresh,"expires_in":expires,"refresh_token_expires_in":5000}

class OAuthTests(unittest.TestCase):
    def test_authorize(self):
        q = parse_qs(urlsplit(authorization_url("client","analytics:read_all","state")).query)
        self.assertEqual(q["redirect_uri"],[REDIRECT_URI])
        self.assertEqual(q["scope"],["analytics:read_all"])
        self.assertEqual(q["response_type"],["code"])
        self.assertNotIn("client_secret",q)

    def test_callback_state(self):
        self.assertEqual(parse_callback("/oauth/callback?state=hello&code=ok","hello"),"ok")
        for path in ["/oauth/callback?state=bad&code=x","/oauth/callback?state=hello&code=a&code=b","/other?state=hello&code=x",
                     "/oauth/callback?state=hello&error=access_denied","/oauth/callback?code=x"]:
            with self.assertRaises(OAuthError): parse_callback(path,"hello")

    def test_expiry_and_rotation(self):
        clock=Mock(return_value=1000)
        exchange=Mock(side_effect=[pair(),pair("access2","refresh2"),pair("access3","refresh3")])
        manager=TokenManager("client","secret",exchange,clock)
        manager.exchange_code("code")
        self.assertEqual(exchange.call_args.args[0]["grant_type"],"authorization_code")
        self.assertEqual(manager.get_token(),"access1")
        clock.return_value=1271
        self.assertEqual(manager.get_token(),"access2")
        self.assertEqual(exchange.call_args.args[0]["refresh_token"],"refresh1")
        manager.invalidate_access()
        self.assertEqual(manager.get_token(),"access3")
        self.assertEqual(exchange.call_args.args[0]["refresh_token"],"refresh2")

    def test_expired_refresh(self):
        clock=Mock(return_value=1000)
        exchange=Mock(return_value=pair())
        manager=TokenManager("client","secret",exchange,clock)
        manager.exchange_code("code")
        clock.return_value=6001
        with self.assertRaises(OAuthError):manager.get_token()
        self.assertEqual(exchange.call_count,1)

    def test_failed_refresh_does_not_replace_tokens(self):
        exchange=Mock(side_effect=[pair(),OAuthError("invalid_grant")])
        manager=TokenManager("client","secret",exchange)
        manager.exchange_code("code")
        manager.invalidate_access()
        with self.assertRaises(OAuthError): manager.get_token()
        self.assertEqual(manager.access,"access1")
        self.assertEqual(manager.refresh,"refresh1")

    def test_401_refresh_deferred(self):
        exchange=Mock(side_effect=[pair(),pair("access2","refresh2")])
        manager=TokenManager("client","secret",exchange)
        manager.exchange_code("code")
        config={"mock_zabbix_port":0,"zabbix_technical_host":"Webex Meetings","site_url":"","demo_interval_seconds":1,"live_interval_seconds":65,"poor_quality_warning_percent":5}
        demo=Demo(config,"live",manager)
        try:
            with patch.object(demo,"send"), patch("webex_api.live_monitoring",side_effect=webex_api.APIError(401)) as api:
                self.assertEqual(demo.poll(),65)
                api.assert_called_once_with("access1","")
                self.assertEqual(exchange.call_count,1)
            self.assertEqual(manager.get_token(),"access2")
        finally: demo.mock.server_close()
