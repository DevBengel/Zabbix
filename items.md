# Item-Katalog für Zabbix
Host: Webex Meetings (technischer Hostname). Item Type: Zabbix trapper. Einheit und Typ auf Zabbix-Version abstimmen.

| Key | Typ | Einheit/Quelle |
|---|---|---|
| webex.meetings.active | Numeric unsigned | Meetings |
| webex.meetings.good | Numeric unsigned | Meetings |
| webex.meetings.poor | Numeric unsigned | Meetings |
| webex.participants.active | Numeric unsigned | Teilnehmer |
| webex.participants.good | Numeric unsigned | Teilnehmer |
| webex.participants.poor | Numeric unsigned | Teilnehmer |
| webex.participants.poor.percent | Numeric float | %; bei 0 Teilnehmern kein neuer Wert |
| webex.participants.peak | Numeric unsigned | Peak seit Start & heute |
| webex.collector.mode | Character | demo/live |
| webex.collector.last.success | Numeric unsigned | unixtime |
| webex.collector.ok | Numeric unsigned | 0/1 |
| webex.demo.audio.loss | Numeric float | % (nur Demo) |
| webex.demo.video.loss | Numeric float | % (nur Demo) |
| webex.demo.latency | Numeric unsigned | ms (nur Demo) |
| webex.cloud.status | Character | nur Demo |
| webex.webhooks.meetings | Numeric unsigned | lokal beobachtete Meetings |
| webex.webhooks.participants | Numeric unsigned | lokal beobachtete Sessions |

Trigger-Vorschläge (keine importierbare Konfiguration): collector.ok=0, keine Messwerte innerhalb etwa 180 s im Live-Modus, poor.percent ≥ 5 bei aktiven Teilnehmern > 0 und frischen Daten. Trigger müssen an die kundenspezifischen Anforderungen angepasst werden und bei veralteten Daten nicht irreführend „OK“ anzeigen.
