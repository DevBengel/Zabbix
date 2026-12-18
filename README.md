# Webex Meetings → Zabbix | Workshop-Starter v0.4

Ziel: Ein lauffähiger PoC für den gemeinsamen Workshop 09:00–15:30 Uhr, **ohne echten Zabbix Server**. Kein Internet oder Token für den Demo-Modus erforderlich. Python 3.10+ genügt, keine pip-Pakete, kein Docker nötig.

## 1. In zwei Minuten starten (Windows / Linux / macOS)

ZIP in einen neuen Ordner entpacken (vorhandene .env niemals überschreiben), Terminal im Verzeichnis `webex-zabbix-poc` öffnen:

```bash
python app.py
```

Unter Linux ggf. `python3 app.py`, unter Windows ggf. `py -3 app.py`.

Browser öffnen: **http://127.0.0.1:8080**

- Normalbetrieb, Spitzenlast und Qualitätsstörung anklicken. Neue Werte kommen alle drei Sekunden.
- Beobachten: Meetings, Teilnehmer, schlechte Qualität, Peak und Länderübersicht.
- Im Empfangsprotokoll sieht man echte Sender-Pakete, die vom simulierten Empfänger angenommen wurden.
- Die Schwellwertanzeige simuliert einen Zabbix Trigger (standardmäßig ≥5 % schlechter Qualität).
- Ctrl+C beendet HTTP-Server, Collector und TCP-Empfänger.
- Bei belegten Ports in config.json dashboard_port / mock_zabbix_port ändern.

Alle Komponenten binden ausschließlich an 127.0.0.1. Die Daten bleiben flüchtig, die Historie enthält höchstens 240 Punkte pro Item, das Empfangsprotokoll die letzten 30 Pakete. Keine Speicherung externer Meeting- oder Nutzer-IDs auf Platte.

## 2. Aufbau

```text
DEMO: Simulator ─────────┐
                         ├─ Collector → Zabbix Sender TCP → Mock Trapper
LIVE: Webex REST API ────┘                                      │
                                                        Browser Dashboard
Optional: signierte Webhook Events ─→ eigene Items ──────────────┘
```

Das Dashboard zeigt ausschließlich Werte, die der lokale TCP-Testempfänger angenommen hat (Länderaufschlüsselung und Collector-Fehler sind ergänzende Metadaten direkt vom Collector). Der Transport nutzt ZBXD + Längenfeld + JSON, nicht nur einen print()-Platzhalter. Der Empfänger prüft Host und Item Keys und liefert eine Zabbix-artige Antwort, implementiert aber keine echte Zabbix-History-Datenbank oder Trigger Engine.

## 3. Echte Webex-Daten statt Simulation

Die seit Januar 2026 dokumentierte Live Monitoring API spart im Workshop den Aufbau einer organisationsweiten Webhook-State-Machine. Sie liefert bereits die aktuellen Meeting- und Teilnehmerzahlen sowie die Zahl guter/schlechter Meetings/Teilnehmer je Organisation bzw. Site und Land.

```http
POST https://webexapis.com/v1/livemonitoring/liveMeetingsByCountry
Authorization: Bearer <Token>
Content-Type: application/json

{}
```

Leerer JSON-Body: alle Meeting-Sites der Kundenorganisation. Optional `site_url` in config.json (z. B. customer.webex.com). Dann wird {"siteUrl": "..."} gesendet.

Voraussetzungen: Webex Pro Pack, Scope analytics:read_all, berechtigter interner Read-only- oder Full-Admin. Limit: 1 Request/Minute je Organisation; das Programm wartet mindestens 65 Sekunden plus Requestlaufzeit. Bei 429 berücksichtigt es numerische Retry-After-Sekunden. Keine parallelen Live-Instanzen oder manuellen Abfragen im laufenden Polling. Bei Fehlern (401/403/429 usw.) bleiben alte Messungen erkennbar erhalten; **keine heimliche Rückkehr zu synthetischen Daten**.

PowerShell:
```powershell
$env:WEBEX_ACCESS_TOKEN = Read-Host "Webex Access Token"
python app.py --mode live
```

Bash:
```bash
read -rs -p "Webex Access Token: " WEBEX_ACCESS_TOKEN
echo
export WEBEX_ACCESS_TOKEN
python3 app.py --mode live
```

Im manuellen Modus kann WEBEX_ACCESS_TOKEN auch in der lokalen .env stehen. Keine Tokens in Screenshots, Git oder geteilten ZIPs. Im manuellen Token-Modus gibt es keinen automatischen Refresh. Alternativ unterstützt v0.4 den interaktiven OAuth-Modus mit automatischem Refresh (siehe Abschnitt 3a).

Live und Demo sind separate Starts, kein Datenmix. Im Live-Modus werden nur dokumentierte aggregierte KPIs dargestellt. Audio-/Video-Packet-Loss in der Demo ist synthetisch und wird im Live-Modus ausgeblendet. Der Peak ist das Maximum der beobachteten Samples seit Prozessstart am lokalen Kalendertag, nicht ein von Cisco geliefertes lückenloses Tagesmaximum.

## 3a. OAuth mit automatischer Token-Erneuerung (neu in v0.4)

Im Webex Developer Portal unter My Webex Apps eine Integration erstellen. Redirect URI exakt: `http://localhost:8765/oauth/callback`. Minimaler Scope: `analytics:read_all`.
Dann:

```bash
python app.py --mode live --auth oauth
```

Client ID und Client Secret in .env eintragen oder bei der ersten Anmeldung eingeben (Secret-Eingabe verdeckt). WEBEX_SCOPES enthält die registrierten Scopes (Default: analytics:read_all). Optionale Prozessumgebungsvariablen überschreiben die Client-Konfiguration.

Der Browser öffnet die Webex Anmeldung mit OAuth State. Nach Einwilligung wird der Code am lokalen Callback empfangen und gegen ein Tokenpaar ausgetauscht. Das Programm erneuert den Access Token automatisch vor Ablauf, verwendet ggf. das rotierte Refresh Token und erzwingt nach einem API-401 die Erneuerung beim nächsten Poll. Für die Demo lässt sich ein echter Refresh sofort auslösen:

```bash
python app.py --mode live --auth oauth --force-refresh
```

Die Tokenwerte werden nicht ausgegeben, aber automatisch in der lokalen .env gespeichert. Bei jedem Refresh werden beide Tokens und Ablaufzeiten gemeinsam atomar ersetzt. Beim nächsten Start verwendet der Collector das gespeicherte Tokenpaar; bei abgelaufenem Access Token wird der Refresh Token verwendet. Mit `--reauthorize` kann eine neue Browser-Anmeldung erzwungen werden. Bei geändertem Client oder Scopes wird erneut autorisiert.

**Klartext-Credentials:** .env ist in .gitignore eingetragen; auf POSIX-Systemen wird sie beim Speichern mit 0600 angelegt. Unter Windows gelten die Ordner-/Benutzer-ACLs. Nicht mit anderen teilen, nicht in ZIPs aufnehmen oder synchronisieren. Das ausgelieferte ZIP enthält nur eine leere Vorlage. Nur ein OAuth-Prozess darf die .env gleichzeitig verwenden; nach hartem Prozessabbruch .env.lock erst löschen, wenn wirklich kein OAuth-Prozess mehr läuft. Kein Produktivbetrieb; Port 8765 nur auf Loopback. Die vollständige Erklärung, Scopes und Übungen stehen in ANLEITUNG.md.

## 4. Weitere API-Endpunkte explorativ testen

**Achtung:** diese CLI gibt die JSON-Antwort vollständig aus; sie kann personenbezogene Daten enthalten. Nur in autorisiertem Tenant und nicht im Beamer/Log verwenden, wenn PII sichtbar sein könnte. Im normalen Live-Dashboard erscheinen nur Aggregate. Für Probes Live-Polling ggf. vorher stoppen.

```bash
python webex_api.py status
python webex_api.py live
python webex_api.py meetings host@example.com
python webex_api.py participants MEETING_INSTANCE_ID
python webex_api.py quality MEETING_INSTANCE_ID
python webex_api.py devices
```

| Probe | Pfad | Berechtigung/Besonderheit |
|---|---|---|
| status | GET https://status.webex.com/components.json | öffentlich |
| live | POST /v1/livemonitoring/liveMeetingsByCountry | analytics:read_all, Pro Pack |
| meetings | GET /v1/meetings?meetingType=meeting&state=inProgress&hostEmail=... | meeting:admin_schedule_read für Admin-Abfragen |
| participants | GET /v1/meetingParticipants?meetingId=... | meeting:admin_participants_read |
| quality | GET /v1/meeting/qualities?meetingId=... | analytics:read_all, Pro Pack; ab ca. 10 Minuten nach Start, höchstens alle 5 Minuten pro Meeting |
| devices | GET /v1/devices | spark-admin:devices_read für Org-Inventar |

Mit `--auth oauth` können die privaten Probes auch eine eigene interaktive OAuth-Autorisierung verwenden (z. B. `python webex_api.py live --auth oauth`). Die CLI nutzt dasselbe gespeicherte Tokenpaar; vorher Dashboard stoppen, damit nicht zwei OAuth-Prozesse auf .env zugreifen. Diese Probes lesen nur eine Antwortseite, keine vollständige Pagination. Die Detailqualität, Geräte und öffentliche Status API sind bewusst nicht automatisch an die Live-KPIs gekoppelt; sie sind nächste Workshop-Module. Bei Abfragen per Host ist die tenantweite Meeting-Abdeckung nicht garantiert. Interessante Felder aus realen Antworten gemeinsam prüfen und erst dann mappen.

## 5. Optional: Webhook-Übung mit lokalen Events

Die Live Monitoring API benötigt keinen Webhook. Seit v0.4 lauscht der Webhook separat auf Port 8766 (nur /webhook, kein Dashboardzugang). Für die spätere ereignisbasierte Erweiterung ist ein kleiner Receiver mit HMAC-SHA1-Prüfung (X-Spark-Signature) enthalten. Standardmäßig abgeschaltet.

Bash:
```bash
export WEBEX_WEBHOOK_SECRET="local-workshop-only"
python app.py
```

PowerShell:
```powershell
$env:WEBEX_WEBHOOK_SECRET = "local-workshop-only"
python app.py
```

Zweites Terminal mit demselben Secret:
```bash
python simulate_webhooks.py
```

Die Items webex.webhooks.meetings und webex.webhooks.participants erscheinen im Dashboard. Sie zählen nur seit Start beobachtete IDs, keine vollständige Org-Auslastung. Doppelte unmittelbar gleiche Join-/Leave-Ereignisse werden per Set abgefangen. Ein später eintreffender Join nach einem Leave kann ohne Timestamp-Reconciliation weiterhin zu Drift führen. Keine automatische Registrierung, kein öffentliches TLS, keine dauerhafte Deduplikation, kein vollständiger Teilnehmerabgleich. Für echte Webhooks wäre eine gesicherte öffentlich erreichbare HTTPS-Route nötig; diesen lokalen Server nicht ungeschützt veröffentlichen.

Registrierungsidee: POST /v1/webhooks, ownedBy=org, resources meetings und meetingParticipants; Event all, Secret aus sicherer Quelle, passende Admin-Scopes. Vor Produktion Payload und Event-Signatur im Tenant validieren.

## 6. Später echter Zabbix

Die Liste in items.md beschreibt die vorgesehenen Items. Zabbix Host mit dem *technischen* Namen Webex Meetings anlegen und passende Trapper Items, Berechtigungen und Typen einrichten. Eine produktive Version kann die vorhandene Funktion send_metrics(address, port, host, metrics) verwenden, statt den lokalen Empfänger in app.py zu starten. Vorher echte Zabbix-Version, TLS (PSK/Zertifikat), Allowed hosts, Item-Definitionen, Fehlerbehandlung und Retention abstimmen. Der enthaltene Sender unterstützt nur unkomprimiertes Klartext-ZBXD. Kein importfertiges Zabbix-Template enthalten.

## 7. Workshop-Roadmap

| Zeit | Aufgabe |
|---|---|
| 09:00–09:30 | Zugriffsvoraussetzungen und lokalen Simulator testen |
| 09:30–10:15 | Normal/Peak/Degraded, Sender-Pakete verstehen |
| 10:15–10:30 | Pause |
| 10:30–11:45 | Echte Live Monitoring API testen, Mapping und Rate Limit |
| 11:45–12:15 | Dashboard-Livebetrieb, Länder und Peak |
| 12:15–13:00 | Mittagspause |
| 13:00–14:00 | Meetings/Participants/Quality-Probes, Testmeeting |
| 14:00–14:15 | Pause |
| 14:15–15:00 | Weitere echte Item-Werte nach Verfügbarkeit einbauen |
| 15:00–15:30 | Demo und Abnahmekriterien, Übergang zu echtem Zabbix |

Abnahme: Demo startet offline; Spitzenlast und Qualitätsstörung erzeugen sichtbare Änderungen, die TCP-Empfangsprotokolle und simulierte Trigger zeigen. Live optional nur mit Pro Pack/Token. Kein echtes Zabbix erforderlich.

Ohne Pro Pack bleibt die Simulation funktionsfähig; optional Meetings/Participants-Webhooks evaluieren. Keine Aussage über echten Cloud-Kapazitätsgrad aus Teilnehmerzahlen.

## 8. Tests

```bash
python -m unittest discover -s tests -v
```

## 9. Quellen

- https://developer.webex.com/admin/docs/api/v1/live-monitoring
- https://developer.webex.com/admin/docs/api/changelog/webex-admin (21.01.2026)
- https://apis.io/apis/webex/webex-live-monitoring-api/ (OpenAPI-Spiegel für Request-/Response-Schema)
- https://developer.webex.com/meeting/docs/api/v1/meetings
- https://developer.webex.com/meeting/docs/api/v1/meeting-qualities
- https://developer.webex.com/admin/docs/register-and-manage-webhooks
- https://developer.webex.com/admin/docs/receive-and-verify-webhooks
- https://developer.webex.com/devices/docs/api/v1/devices
- https://www.zabbix.com/documentation/current/en/manual/concepts/sender/sender_protocol

Dokumentationsstand 18.12.2026. **Nicht gegen einen echten Webex-Tenant oder Zabbix Server getestet.** Kein produktionsreifes System; alle synthetischen Messwerte sind entsprechend gekennzeichnet.


## Workshop-Fallback v0.4

Siehe WORKSHOP-FALLBACK.md für den Entscheidungsbaum, Preflight, ngrok, den getrennten Webhook-Receiver, den Event-Modus und die Offline-OAuth-Übung.
