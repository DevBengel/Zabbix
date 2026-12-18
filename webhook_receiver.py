"""Optional exercise: signed Webex-like events. Counts observed sessions only."""
import hashlib
import hmac
import threading


def valid_signature(body, signature, secret):
    return bool(secret and signature and hmac.compare_digest(
        hmac.new(secret.encode(), body, hashlib.sha1).hexdigest(), signature))


class ObservedEvents:
    def __init__(self):
        self.lock = threading.Lock()
        self.active = {}
        self.ended = set()

    def apply(self, event):
        resource, action = event.get("resource"), event.get("event")
        data = event.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("Invalid data")
        with self.lock:
            if resource == "meetings" and action in ("started", "ended"):
                mid = data.get("id")
                if not isinstance(mid, str) or not mid:
                    raise ValueError("Missing meeting ID")
                if action == "ended":
                    self.active.pop(mid, None)
                    self.ended.add(mid)
                elif mid not in self.ended:
                    self.active.setdefault(mid, set())
            elif resource == "meetingParticipants" and action in ("joined", "left"):
                mid, pid = data.get("meetingId"), data.get("id")
                if not all(isinstance(v, str) and v for v in (mid, pid)):
                    raise ValueError("Missing meeting/participant ID")
                if mid not in self.ended:
                    members = self.active.setdefault(mid, set())
                    if action == "joined":
                        members.add(pid)
                    else:
                        members.discard(pid)
            else:
                raise ValueError("Unsupported event")
            return {"webex.webhooks.meetings": len(self.active),
                    "webex.webhooks.participants": sum(map(len, self.active.values()))}
