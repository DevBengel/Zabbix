"""Webex Authorization Code + refresh token, local workshop (.env token persistence)."""
import argparse
import getpass
import hmac
import json
import math
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from env_store import EnvStore

AUTHORIZE_URL = "https://webexapis.com/v1/authorize"
TOKEN_URL = "https://webexapis.com/v1/access_token"
DEFAULT_SCOPES = "analytics:read_all"
REDIRECT_URI = "http://localhost:8765/oauth/callback"


class OAuthError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def token_request(fields):
    request = urllib.request.Request(TOKEN_URL, data=urllib.parse.urlencode(fields).encode(),
                                    headers={"Content-Type": "application/x-www-form-urlencoded",
                                             "Accept": "application/json"}, method="POST")
    try:
        # Never forward a client secret or refresh token across a redirect.
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            result = json.load(response)
    except urllib.error.HTTPError as error:
        # Only known OAuth codes; never print potentially sensitive response body.
        known = {"invalid_grant", "invalid_client", "invalid_request", "unauthorized_client",
                 "unsupported_grant_type", "invalid_scope"}
        try:
            code = json.loads(error.read(4096)).get("error")
        except (ValueError, AttributeError):
            code = None
        extra = f" ({code})" if isinstance(code, str) and code in known else ""
        raise OAuthError(f"OAuth HTTP {error.code}{extra}; check client/authorization") from None
    except (OSError, ValueError):
        raise OAuthError("OAuth transport or response error") from None
    if not isinstance(result, dict):
        raise OAuthError("OAuth response is not a JSON object")
    return result


def validate_redirect(uri):
    parsed = urllib.parse.urlsplit(uri)
    if parsed.path != "/oauth/callback" or parsed.query or parsed.fragment or parsed.username or parsed.password or not parsed.hostname:
        raise OAuthError("Redirect URI must end in /oauth/callback without query, fragment or credentials")
    if parsed.scheme == "http" and parsed.hostname in ("localhost", "127.0.0.1") and parsed.port == 8765:
        return uri
    if parsed.scheme == "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        return uri
    raise OAuthError("Use HTTP loopback port 8765 or a public HTTPS callback URI")


def authorization_url(client_id, scopes, state, redirect_uri=REDIRECT_URI):
    return AUTHORIZE_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": validate_redirect(redirect_uri),
        "scope": scopes, "state": state})


def parse_callback(path, expected_state):
    parts = urllib.parse.urlsplit(path)
    if parts.path != "/oauth/callback":
        raise OAuthError("Wrong callback path")
    data = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
    state = data.get("state", [])
    if len(state) != 1 or not hmac.compare_digest(state[0].encode("utf-8"), expected_state.encode("utf-8")):
        raise OAuthError("Invalid OAuth state")
    if "error" in data:
        raise OAuthError("Authorization denied or interrupted")
    code = data.get("code", [])
    if len(code) != 1 or not code[0]:
        raise OAuthError("Missing or ambiguous authorization code")
    return code[0]


def authorize_interactively(client_id, scopes, timeout=180, redirect_uri=REDIRECT_URI):
    state = secrets.token_urlsafe(32)
    result = {}
    class Callback(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.connection.settimeout(5)

        def log_message(self, fmt, *args):
            pass  # callback URL contains authorization code

        def do_GET(self):
            try:
                code = parse_callback(self.path, state)
            except OAuthError as error:
                # A forged request may not close the legitimate authorization window.
                if str(error) == "Authorization denied or interrupted":
                    result["error"] = str(error)
                status, message = 400, "OAuth callback rejected. Check terminal."
            else:
                result["code"] = code
                status, message = 200, "Authorization code received. Return to the workshop terminal."
            body = message.encode()
            self.send_response(status)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Content-Length",str(len(body)))
            self.send_header("Cache-Control","no-store")
            self.send_header("Referrer-Policy","no-referrer")
            self.end_headers()
            self.wfile.write(body)
    with HTTPServer(("127.0.0.1", 8765), Callback) as server:
        server.timeout = 1
        url = authorization_url(client_id, scopes, state, redirect_uri)
        print("Open this Webex authorization URL in your local browser if it does not open automatically:")
        print(url, flush=True)
        webbrowser.open(url)
        deadline = time.monotonic() + timeout
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if "code" not in result:
        raise OAuthError(result.get("error", "OAuth callback timeout"))
    return result["code"]


class TokenManager:
    """Serialized refresh; optionally persist complete token pair to a locked .env."""
    def __init__(self, client_id, client_secret, exchange=token_request, clock=time.time, store=None, scopes=DEFAULT_SCOPES, redirect_uri=REDIRECT_URI):
        self.client_id, self.client_secret = client_id, client_secret
        self.exchange, self.clock = exchange, clock
        self.lock = threading.Lock()
        self.access = self.refresh = None
        self.expires_at = self.refresh_expires_at = None
        self.refresh_after = 0
        self.store, self.scopes = store, scopes
        self.redirect_uri = validate_redirect(redirect_uri)
        self.dirty = False

    def restore(self, values):
        if values.get("WEBEX_TOKEN_CLIENT_ID") != self.client_id or values.get("WEBEX_TOKEN_SCOPES") != self.scopes:
            return False
        refresh, access = values.get("WEBEX_REFRESH_TOKEN"), values.get("WEBEX_ACCESS_TOKEN")
        if not refresh:
            return False
        def timestamp(key):
            raw = values.get(key)
            if not raw:
                return None
            try:
                n = float(raw)
                if math.isfinite(n) and n > 0:
                    return n
            except ValueError:
                pass
            raise OAuthError("Invalid OAuth expiry in .env; use --reauthorize")
        access_expiry = timestamp("WEBEX_ACCESS_TOKEN_EXPIRES_AT")
        refresh_expiry = timestamp("WEBEX_REFRESH_TOKEN_EXPIRES_AT")
        if refresh_expiry is not None and self.clock() >= refresh_expiry:
            return False
        self.access, self.refresh = access, refresh
        self.expires_at, self.refresh_expires_at = access_expiry, refresh_expiry
        self.refresh_after = max(0, access_expiry - 120) if access_expiry is not None else 0
        return True

    def _persist(self):
        if self.store is None:
            return
        self.store.update({
            "WEBEX_CLIENT_ID": self.client_id,
            "WEBEX_CLIENT_SECRET": self.client_secret,
            "WEBEX_SCOPES": self.scopes,
            "WEBEX_OAUTH_REDIRECT_URI": self.redirect_uri,
            "WEBEX_ACCESS_TOKEN": self.access,
            "WEBEX_REFRESH_TOKEN": self.refresh,
            "WEBEX_ACCESS_TOKEN_EXPIRES_AT": str(self.expires_at),
            "WEBEX_REFRESH_TOKEN_EXPIRES_AT": str(self.refresh_expires_at) if self.refresh_expires_at is not None else "",
            "WEBEX_TOKEN_CLIENT_ID": self.client_id,
            "WEBEX_TOKEN_SCOPES": self.scopes,
        })
        self.dirty = False

    def _accept(self, response):
        now = self.clock()
        access = response.get("access_token")
        refresh = response.get("refresh_token") or self.refresh
        if not isinstance(access, str) or not access or not isinstance(refresh, str) or not refresh:
            raise OAuthError("OAuth response does not contain a valid token pair")
        try:
            lifetime = int(response["expires_in"])
            refresh_lifetime = int(response["refresh_token_expires_in"]) if "refresh_token_expires_in" in response else None
        except (KeyError, ValueError, TypeError):
            raise OAuthError("Invalid token expiration") from None
        if lifetime <= 0 or (refresh_lifetime is not None and refresh_lifetime <= 0):
            raise OAuthError("Token already expired")
        replacement_refresh_expiry = now + refresh_lifetime if refresh_lifetime is not None else self.refresh_expires_at
        self.access, self.refresh = access, refresh
        self.expires_at = now + lifetime
        self.refresh_expires_at = replacement_refresh_expiry
        self.refresh_after = now + lifetime - min(120, lifetime / 10)
        if self.store is not None:
            self.dirty = True
            self._persist()

    def _request(self, **fields):
        return self.exchange({"client_id": self.client_id, "client_secret": self.client_secret, **fields})

    def exchange_code(self, code):
        with self.lock:
            self._accept(self._request(grant_type="authorization_code", code=code, redirect_uri=self.redirect_uri))

    def get_token(self):
        with self.lock:
            if self.dirty:
                self._persist()
            if self.access and self.clock() < self.refresh_after:
                return self.access
            if not self.refresh:
                raise OAuthError("No refresh token; authorize again")
            if self.refresh_expires_at is not None and self.clock() >= self.refresh_expires_at:
                raise OAuthError("Refresh token expired; restart with --reauthorize")
            self._accept(self._request(grant_type="refresh_token", refresh_token=self.refresh))
            print("OAuth access token renewed (token values hidden).", flush=True)
            return self.access

    def invalidate_access(self):
        with self.lock:
            self.refresh_after = 0


def login(reauthorize=False):
    store = EnvStore()
    store.acquire()
    try:
        values = store.read()
        client_id = os.getenv("WEBEX_CLIENT_ID", values.get("WEBEX_CLIENT_ID", "")) or input("Webex Integration Client ID: ").strip()
        client_secret = os.getenv("WEBEX_CLIENT_SECRET", values.get("WEBEX_CLIENT_SECRET", "")) or getpass.getpass("Webex Integration Client Secret: ")
        scopes = " ".join((os.getenv("WEBEX_SCOPES", values.get("WEBEX_SCOPES", DEFAULT_SCOPES)) or DEFAULT_SCOPES).split())
        if not client_id or not client_secret or not scopes:
            raise OAuthError("Client ID, secret and scopes are required")
        redirect = os.getenv("WEBEX_OAUTH_REDIRECT_URI", values.get("WEBEX_OAUTH_REDIRECT_URI", REDIRECT_URI)) or REDIRECT_URI
        manager = TokenManager(client_id, client_secret, store=store, scopes=scopes, redirect_uri=redirect)
        if not reauthorize and manager.restore(values):
            # Expired access token refreshes automatically; an invalid grant requires explicit reauthorization.
            manager.get_token()
            print("OAuth token pair reused from .env (values hidden).", flush=True)
        else:
            manager.exchange_code(authorize_interactively(client_id, scopes, redirect_uri=redirect))
            print("OAuth authorization successful; token pair saved to .env (values hidden).", flush=True)
        return manager
    except BaseException:
        store.close()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Authorize OAuth and persist token pair in local .env")
    parser.add_argument("--force-refresh", action="store_true")
    parser.add_argument("--reauthorize", action="store_true", help="Ignore saved token pair and start new browser consent")
    args = parser.parse_args()
    try:
        manager = login(reauthorize=args.reauthorize)
        if args.force_refresh:
            manager.invalidate_access()
            manager.get_token()
        print("Token check successful. Token pair kept in .env.")
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"OAuth failed: {exc}\n")
