"""Offline classroom model of OAuth code + token exchange + rotation.
No network, no browser, no real .env, no Webex credentials.
"""
from pathlib import Path
import tempfile
import secrets
from urllib.parse import urlencode
from oauth import TokenManager, parse_callback, authorization_url
from env_store import EnvStore

class MockAuthorizationServer:
    def __init__(self):
        self.code = "mock-code-" + secrets.token_hex(8)
        self.refresh = None
        self.serial = 0

    def exchange(self, fields):
        if fields.get("client_id") != "offline-client" or fields.get("client_secret") != "offline-secret":
            raise ValueError("MOCK invalid_client")
        if fields.get("grant_type") == "authorization_code":
            if self.code is None or fields.get("code") != self.code:
                raise ValueError("MOCK invalid_grant")
            self.code = None
        elif fields.get("grant_type") == "refresh_token":
            if not self.refresh or fields.get("refresh_token") != self.refresh:
                raise ValueError("MOCK invalid_grant (rotated)")
        else:
            raise ValueError("MOCK unsupported grant")
        self.serial += 1
        self.refresh = f"MOCK-refresh-{self.serial}"
        return {"access_token":f"MOCK-access-{self.serial}", "refresh_token":self.refresh,
                "expires_in":300,"refresh_token_expires_in":3600}


def run():
    print("OFFLINE OAuth model: all credentials and responses are synthetic; no web requests.")
    server = MockAuthorizationServer()
    state = secrets.token_urlsafe(24)
    # Build shape only. Never open or request the real URL.
    url = authorization_url("offline-client","analytics:read_all",state)
    assert "response_type=code" in url
    print("1. Authorization request: response_type=code, scope=analytics:read_all, random state.")
    callback = "/oauth/callback?" + urlencode({"code":server.code,"state":state})
    print("2. Simulated authorization/consent: validate state and accept code.")
    code = parse_callback(callback,state)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory)/".env"
        store=EnvStore(path)
        store.acquire()
        try:
            manager=TokenManager("offline-client","offline-secret",exchange=server.exchange,store=store)
            manager.exchange_code(code)
            print("3. Form request grant_type=authorization_code: received synthetic token pair.")
            old_refresh=store.read()["WEBEX_REFRESH_TOKEN"]
            manager.invalidate_access()
            manager.get_token()
            assert store.read()["WEBEX_REFRESH_TOKEN"] != old_refresh
            print("4. grant_type=refresh_token: access token renewed, refresh token rotated and persisted.")
        finally:store.close()
        store=EnvStore(path)
        store.acquire()
        try:
            restarted=TokenManager("offline-client","offline-secret",exchange=server.exchange,store=store)
            assert restarted.restore(store.read())
            assert restarted.get_token()=="MOCK-access-2"
            print("5. Restart: reused the saved token pair without authorization.")
        finally:store.close()
    print("PASS: temporary credentials deleted, existing project .env untouched.")

if __name__ == "__main__":
    run()
