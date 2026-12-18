"""Local preflight without Internet or token output."""
import json
from pathlib import Path
import shutil
import socket
import sys
from env_store import read_env, ENV_FILE
from oauth import validate_redirect, REDIRECT_URI

def main():
    config=json.loads((Path(__file__).parent/"config.json").read_text())
    values=read_env()
    print("Python:",sys.version.split()[0], "OK" if sys.version_info >= (3,10) else "REQUIRES >=3.10")
    for title,port in (("Dashboard",config["dashboard_port"]),("Mock Zabbix",config["mock_zabbix_port"]),("OAuth",8765),("Webhook",config.get("webhook_port",8766))):
        try:
            with socket.socket() as sock: sock.bind(("127.0.0.1",port))
            print(f"{title} TCP {port}: FREE (at check time)")
        except OSError:print(f"{title} TCP {port}: OCCUPIED")
    print("ngrok CLI:", "found" if shutil.which("ngrok") else "not found (optional)")
    print("OAuth Client ID:", "configured" if values.get("WEBEX_CLIENT_ID") else "missing / prompt")
    print("OAuth Client Secret:", "configured" if values.get("WEBEX_CLIENT_SECRET") else "missing / prompt")
    print("Refresh Token:", "saved" if values.get("WEBEX_REFRESH_TOKEN") else "not saved")
    print("Webhook Secret:", "configured" if values.get("WEBEX_WEBHOOK_SECRET") else "not configured")
    print("Redirect:", "valid" if validate_redirect(values.get("WEBEX_OAUTH_REDIRECT_URI") or REDIRECT_URI) else "invalid")
    print("OAuth lock:", "present (verify process before removing)" if ENV_FILE.with_name(".env.lock").exists() else "not present")
    print("Offline checks only. Tenant, Pro Pack, proxy and scopes must be tested separately.")
if __name__=="__main__":
    main()
