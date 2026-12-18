"""Translate live monitoring API response to stable Zabbix item keys."""
import random
import time

KEYS = {
    "totalLiveMeetingCount": "webex.meetings.active",
    "totalLiveParticipantCount": "webex.participants.active",
    "totalGoodQualityLiveMeetingCount": "webex.meetings.good",
    "totalGoodQualityLiveParticipantCount": "webex.participants.good",
    "totalBadQualityMeetingCount": "webex.meetings.poor",
    "totalBadQualityParticipantCount": "webex.participants.poor",
}
ALLOWED = set(KEYS.values()) | {
    "webex.participants.poor.percent", "webex.participants.peak",
    "webex.collector.last.success", "webex.collector.ok", "webex.collector.mode",
    "webex.cloud.status", "webex.demo.audio.loss", "webex.demo.video.loss",
    "webex.demo.latency", "webex.webhooks.meetings", "webex.webhooks.participants"
}


def normalize(data):
    metrics = {}
    for field, key in KEYS.items():
        value = data.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"Missing/invalid integer: {field}")
        metrics[key] = value
    total = metrics["webex.participants.active"]
    poor = metrics["webex.participants.poor"]
    if poor > total:
        raise ValueError("Poor participant count exceeds total")
    if total:
        metrics["webex.participants.poor.percent"] = round(100 * poor / total, 2)
    return metrics


class Simulator:
    def __init__(self):
        self.rng = random.Random(42)
        self.step = 0

    def sample(self, scenario):
        self.step += 1
        total = {"normal": 180, "peak": 620, "degraded": 450}[scenario] + self.rng.randint(-12, 12)
        meetings = max(1, total // 6)
        ratio = {"normal": .015, "peak": .035, "degraded": .19}[scenario]
        poor = int(total * ratio)
        poor_meetings = min(meetings, max(1, poor // 3))
        data = {"siteUrls": ["demo.invalid"], "totalLiveMeetingCount": meetings,
                "totalLiveParticipantCount": total, "totalGoodQualityLiveMeetingCount": meetings - poor_meetings,
                "totalGoodQualityLiveParticipantCount": total - poor,
                "totalBadQualityMeetingCount": poor_meetings, "totalBadQualityParticipantCount": poor,
                "locations": []}
        remaining = total
        for i, country in enumerate(["Germany", "France", "United Kingdom"]):
            count = remaining if i == 2 else round(total * [0.65, 0.20][i])
            remaining -= count
            data["locations"].append({"country": country, "liveParticipantCount": count,
                                      "badQualityLiveParticipantCount": round(count * ratio)})
        loss = {"normal": .2, "peak": .9, "degraded": 5.4}[scenario]
        extras = {"webex.demo.audio.loss": round(loss / 2 + self.rng.random() * .1, 2),
                  "webex.demo.video.loss": round(loss + self.rng.random() * .3, 2),
                  "webex.demo.latency": int(35 + loss * 38),
                  "webex.cloud.status": "SIMULATED: Operational"}
        return data, extras
