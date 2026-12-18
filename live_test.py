import urllib.request
import urllib.error
import json

from env_store import setting

token = setting("WEBEX_ACCESS_TOKEN")

url = (
    "https://analytics.webexapis.com/v1/"
    "livemonitoring/liveMeetingsByCountry"
)

payload = {
    "siteUrl": "cb14603b.webex.com"
}

request = urllib.request.Request(
    url,
    data=json.dumps(payload).encode("utf-8"),
    headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    },
    method="POST"
)

try:
    with urllib.request.urlopen(request, timeout=30) as response:
        print("HTTP Status:", response.status)
        print(response.read().decode("utf-8"))

except urllib.error.HTTPError as error:
    print("HTTP Status:", error.code)
    print(error.read().decode("utf-8"))

except urllib.error.URLError as error:
    print("Connection Error:", error.reason)
