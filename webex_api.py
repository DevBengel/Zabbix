"""Read-only Webex REST probes. OAuth tokens managed in local .env."""
import argparse
from env_store import setting
import json
import os
import urllib.error
import urllib.parse
import urllib.request

BASE = "https://webexapis.com/v1"
ANALYTICS_BASE = "https://analytics.webexapis.com/v1"
LIVE_PATH = "/livemonitoring/liveMeetingsByCountry"


class APIError(RuntimeError):
    def __init__(self, code, retry_after=None):
        self.code, self.retry_after = code, retry_after
        super().__init__(f"Webex HTTP {code}")


def request(url, token=None, body=None):
    headers = {"Accept": "application/json", "User-Agent": "Webex-Zabbix-PoC/1.0"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, headers=headers,
                                 data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=15) as result:
            return json.load(result)
    except urllib.error.HTTPError as error:
        print("Request URL:", req.full_url)
        print("Request Method:", req.get_method())
        print("HTTP Status:", error.code)
        print("Response Body:", error.read().decode(
            "utf-8", errors="replace"
        ))

        raise APIError(error.code, error.headers.get("Retry-After")) from None
        


def live_monitoring(token, site_url=""):
    url = (
        "https://analytics.webexapis.com/v1/"
        "livemonitoring/liveMeetingsByCountry"
    )

    payload = {"siteUrl": site_url} if site_url else {}

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json"
        },
        method="POST"
    )

    print("Live API URL:", url, flush=True)
    print("Payload:", payload, flush=True)

    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            print("HTTP Status:", response.status, flush=True)
            return json.load(response)

    except urllib.error.HTTPError as error:
        print(error.read().decode("utf-8"), flush=True)
        raise APIError(
            error.code,
            error.headers.get("Retry-After")
        ) from None

def status():
    return request("https://status.webex.com/components.json")


def probe(token, resource, identifier=None):
    paths = {
        "meetings": "/meetings?" + urllib.parse.urlencode({"meetingType": "meeting", "state": "inProgress", **({"hostEmail": identifier} if identifier else {})}),
        "participants": "/meetingParticipants?" + urllib.parse.urlencode({"meetingId": identifier or ""}),
        "quality": "/meeting/qualities?" + urllib.parse.urlencode({"meetingId": identifier or ""}),
        "devices": "/devices",
    }
    if resource in ("participants", "quality") and not identifier:
        raise ValueError("Meeting Instance ID required")
    return request(BASE + paths[resource], token)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Read-only Webex API explorer; output may contain PII")
    parser.add_argument("resource", choices=["live", "status", "meetings", "participants", "quality", "devices"])
    parser.add_argument("identifier", nargs="?", help="Site URL, host email or meeting instance ID")
    parser.add_argument("--auth", choices=["token", "oauth"], default="token")
    parser.add_argument("--reauthorize", action="store_true")
    args = parser.parse_args()
    token = setting("WEBEX_ACCESS_TOKEN")
    if args.resource != "status" and args.auth == "token" and not token:
        parser.error("Set WEBEX_ACCESS_TOKEN or use --auth oauth")
    try:
        if args.resource != "status" and args.auth == "oauth":
            import oauth
            token = oauth.login(reauthorize=args.reauthorize).get_token()
        result = status() if args.resource == "status" else live_monitoring(token, args.identifier or "") if args.resource == "live" else probe(token, args.resource, args.identifier)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (RuntimeError, ValueError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")
