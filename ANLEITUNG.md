# Webex Meetings Monitoring mit Zabbix – Workshop-Anleitung

**Starterkit v0.4 · Stand 18.12.2026 · Workshop 09:00–15:30 Uhr**

## 1. Ziel und Architektur

Ziel ist ein funktionsfähiger Proof of Concept zur Überwachung der Webex-Meeting-Nutzung und der Medienqualität. Da im Workshop kein Zabbix Server verfügbar ist, wird der Empfang simuliert. Die Anbindung von Webex kann zunächst ebenfalls simuliert und danach auf echte Daten umgeschaltet werden.

```mermaid
flowchart LR
    A[Simulator] --> C[Python Collector]
    B[Webex Live Monitoring API] --> C
    O[Webex OAuth Authorization Server] -->|Access Token| C
    C -->|ZBXD JSON TCP 10051| Z[Mock Zabbix Receiver]
    Z --> D[Dashboard HTTP 8080]
```

Der Receiver beantwortet tatsächlich Zabbix-Sender-Pakete und hält die empfangenen Item-Werte im Arbeitsspeicher. Er simuliert weder eine komplette Zabbix-Datenbank noch eine vollständige Trigger Engine.

## 2. Voraussetzungen und Start

- Python 3.10 oder höher, keine zusätzlichen Python-Pakete erforderlich.
- Für den lokalen Demo-Modus: kein Internet, kein Webex-Account und kein Zabbix.
- Für Live: Internetzugang, Webex Pro Pack, interner Kundenadministrator mit API-Berechtigung.
- Lokale freie Ports 8080 (Dashboard), 10051 (Empfänger) und optional 8765 (OAuth Callback) sowie 8766 (separater Webhook-Receiver).

ZIP v0.4 in einen neuen Ordner entpacken (vorhandene .env nicht überschreiben) und im Ordner `webex-zabbix-poc` starten:

```bash
python app.py
```

Unter Windows alternativ `py -3 app.py`, unter Linux/macOS ggf. `python3 app.py`.

Browser: <http://127.0.0.1:8080>

### Übung 1: Simulation

1. Normalbetrieb wählen und die empfangenen Items beobachten.
2. Spitzenlast wählen; nach dem nächsten Poll steigen die Teilnehmerzahlen deutlich.
3. Qualitätsstörung auswählen. Der Anteil schlechter Medienqualität steigt über den Demo-Schwellwert von 5 %.
4. Zum Normalbetrieb zurückkehren: Der Alarm verschwindet, der Peak bleibt erhalten.
5. Das Empfangsprotokoll und die einzelnen Zabbix Item Keys kontrollieren.

| Szenario | Teilnehmer (ca.) | Schlechte Qualität (ca.) |
|---|---:|---:|
| Normal | 180 | 1,5 % |
| Peak | 620 | 3,5 % |
| Degraded | 450 | 19 % |

Alle diese Werte einschließlich der Packet-Loss-Graphen sind künstlich. Ctrl+C beendet das Programm. Ein Neustart löscht die lokale Historie.

### Konfiguration

```json
{
  "dashboard_port": 8080,
  "mock_zabbix_port": 10051,
  "zabbix_technical_host": "Webex Meetings",
  "site_url": "",
  "live_interval_seconds": 65,
  "demo_interval_seconds": 3,
  "poor_quality_warning_percent": 5
}
```

Ports sind in config.json änderbar. OAuth nutzt lokal Port 8765; die registrierte Redirect URI ist via WEBEX_OAUTH_REDIRECT_URI konfigurierbar. Der separate Webhook-Receiver nutzt Port 8766. Bei einer leeren site_url umfasst der Live-Aufruf alle Meeting-Sites der Kundenorganisation. Für eine bestimmte Site dort deren FQDN eintragen. Im Live-Modus setzt der Collector mindestens 65 Sekunden Abstand nach Abschluss eines Polls.

## 3. Webex Live Monitoring API

Cisco hat die Schnittstelle am 21. Januar 2026 angekündigt. Sie liefert aggregierte Live-Meeting-Kennzahlen und eine Länderaufschlüsselung für eine oder alle Meeting-Sites einer Kundenorganisation. Sie ist für den Workshop besonders geeignet, weil die gleichzeitigen Teilnehmer und Meetings bereits von Cisco gezählt werden. Eine aufwendige Echtzeit-Teilnehmerzählung mit Webhooks ist dafür zunächst nicht erforderlich.

### REST Request

```http
POST https://webexapis.com/v1/livemonitoring/liveMeetingsByCountry
Authorization: Bearer <ACCESS_TOKEN>
Content-Type: application/json
Accept: application/json

{}
```

Obwohl POST verwendet wird, handelt es sich funktional um eine Abfrage. Der JSON-Body steuert den Umfang der Daten.

| Body | Bedeutung |
|---|---|
| `{}` | Alle Sites der Kundenorganisation |
| `{"siteUrl":"customer.webex.com"}` | Eine Meeting-Site |
| `{"siteIds":[1234567,2345678]}` | Auswahl mehrerer Site-IDs laut Schema |

Die dritte Variante wird von der API unterstützt, ist aber noch nicht in config.json implementiert. Die IDs sind illustrative Platzhalter.

### Beispielantwort (synthetische, konsistente Werte)

```json
{
  "siteUrls": ["customer.webex.com"],
  "totalLiveMeetingCount": 34,
  "totalLiveParticipantCount": 186,
  "totalGoodQualityLiveMeetingCount": 30,
  "totalGoodQualityLiveParticipantCount": 172,
  "totalBadQualityMeetingCount": 4,
  "totalBadQualityParticipantCount": 14,
  "locations": [
    {
      "country": "Germany",
      "countryLatitude": 51.16,
      "countryLongitude": 10.45,
      "liveMeetingCount": 34,
      "liveParticipantCount": 186,
      "goodQualityLiveMeetingCount": 30,
      "goodQualityLiveParticipantCount": 172,
      "badQualityLiveMeetingCount": 4,
      "badQualityLiveParticipantCount": 14
    }
  ]
}
```

### Mapping zu Zabbix

| JSON-Feld | Zabbix Item | Beispiel |
|---|---|---:|
| totalLiveMeetingCount | webex.meetings.active | 34 |
| totalLiveParticipantCount | webex.participants.active | 186 |
| totalGoodQualityLiveMeetingCount | webex.meetings.good | 30 |
| totalGoodQualityLiveParticipantCount | webex.participants.good | 172 |
| totalBadQualityMeetingCount | webex.meetings.poor | 4 |
| totalBadQualityParticipantCount | webex.participants.poor | 14 |

Der Collector berechnet zusätzlich:

- `webex.participants.poor.percent` = 100 × 14 / 186 = **7,53 %**.
- `webex.participants.peak` = Maximum der seit Prozessstart am lokalen Kalendertag beobachteten Samples.
- `webex.collector.last.success` = Zeitpunkt des letzten akzeptierten Messwertpakets als Unix-Zeit.
- `webex.collector.ok` = 1 bei Erfolg, 0 bei Fehler.

Bei null Teilnehmern gibt es keinen neuen Prozentwert. Ein alter Wert darf dann nicht als aktuelle Qualitätsmessung gelten. Der Länder-Breakdown wird im Dashboard angezeigt; er ist noch nicht als einzelne Zabbix Items exportiert.

### Qualität richtig interpretieren

Die Live Monitoring API liefert aggregierte Cisco-Qualitätsklassen (good/bad), keine einzelnen RTP-Messwerte. Ergänzende Cisco-Hilfe zu Control Hub Live Meetings beschreibt u. a. Paketverlust- und Latenzgrenzen sowie zeitliche Auswertungsfenster. Ob alle Merkmale exakt identisch in die öffentliche API übertragen werden, sollte mit realen Daten abgeglichen werden.

Die im Starterkit eingestellte Schwelle von 5 % bedeutet **5 % schlecht klassifizierte Teilnehmer**, nicht 5 % Netzwerkpaketverlust. Sie ist ein frei gewähltes Monitoring-Kriterium und kein Cisco-SLA.

- Ein Teilnehmer ist keine garantierte eindeutige Person und keine garantierte aktive Kamera.
- Meetingzahlen nach Ländern können sich überschneiden, wenn Teilnehmer mehrerer Länder am selben Meeting teilnehmen. Nicht zu einem Org-Gesamtwert aufsummieren.
- Parallelität ist ein Indikator für Nutzung, keine prozentuale Cloud-Kapazitätsauslastung.
- Die Abfrage ist ein zeitdiskreter Snapshot, keine lückenlose Echtzeit-Telemetrie.
- Für Jitter, Latenz, getrennten Audio-/Video-Packet-Loss und Detaildiagnostik die Meeting Qualities API ergänzend untersuchen.

## 4. OAuth 2.0 – welche Scopes?

Für den PoC genügt für den primären Endpunkt **ein Scope**:

| Scope | Verwendung | Priorität |
|---|---|---|
| analytics:read_all | Live Monitoring, Meeting Qualities, unterstützte Reports | Pflicht für Live |
| meeting:admin_schedule_read | Meetings und Meeting-Webhooks organisationsweit | Optional |
| meeting:admin_participants_read | Teilnehmer und Participant-Webhooks organisationsweit | Optional |
| spark-admin:devices_read | Organisationsweites Geräteinventar | Optional |
| spark-admin:video_mesh_api_read | Video Mesh Monitoring, sofern eingesetzt | Optional, nicht im Collector implementiert |

Die öffentliche Status API benötigt keinen Token. Für Meetings und Participants sind die jeweils erforderlichen Admin-Rollen zusätzlich zum Scope nötig. Für Live Monitoring verlangt Cisco einen internen Read-only- oder Full-Admin (keinen externen Admin) sowie Pro Pack. Für Webhook-Registrierungen organisationsweit sind insbesondere die dafür vorgesehenen Full-Admin-Rechte erforderlich.

Keine Schreibrechte, Messaging-Rechte, Recording- oder Transcript-Rechte für den beschriebenen PoC beantragen. Der Refresh benötigt im regulären Webex-Integration-Flow keinen separaten Monitoring-Scope und keine erneute Freigabe, solange die bestehende Autorisierung gültig ist. Bei Scope-Erweiterungen erneut autorisieren.

### Integration im Developer Portal anlegen

1. <https://developer.webex.com/> öffnen und mit einem berechtigten Konto anmelden.
2. My Webex Apps → Create a New App → Create an Integration auswählen.
3. Namen vergeben, etwa **Webex Zabbix Workshop**; die Beschreibung sollte den Zweck des Monitorings benennen.
4. Als Redirect URI exakt eintragen:

   `http://localhost:8765/oauth/callback`

5. Mindestens den Scope `analytics:read_all` auswählen; optionale Scopes nur für tatsächlich geplante Aufgaben.
6. Integration erstellen, Client ID und Client Secret geschützt halten. Das Secret nur lokal in .env hinterlegen oder verdeckt eingeben; nicht in die ZIP, config.json, Git oder Beamer-Ausgaben kopieren.
7. Der autorisierende Benutzer muss ein entsprechender interner Administrator im Kundentenant sein. Die Registrierung allein erteilt keine Berechtigung.

Der Callback wird nur lokal auf 127.0.0.1 angenommen; für ngrok kann WEBEX_OAUTH_REDIRECT_URI auf eine registrierte öffentliche HTTPS-URI mit /oauth/callback gesetzt werden; bei Localhost muss der Browser auf demselben Rechner laufen. Der Redirect URI muss exakt mit der Registrierung übereinstimmen. HTTP auf Loopback ist für diesen Workshop angelehnt an das offizielle lokale OAuth-Beispiel; produktiv HTTPS verwenden.

## 5. Der OAuth Authorization Code Flow

```mermaid
sequenceDiagram
    participant U as Administrator / Browser
    participant C as Python Collector (OAuth Client)
    participant W as Webex Authorization Server
    participant A as Webex REST API
    C->>U: Authorization URL öffnen (scope + state)
    U->>W: Anmeldung und Freigabe
    W-->>U: Redirect zur lokalen Callback-URI mit code + state
    U->>C: GET /oauth/callback
    Note over C: State prüfen, Code nur einmal nutzen
    C->>W: POST /v1/access_token (authorization_code)
    W-->>C: Access Token + Refresh Token + Ablaufzeiten
    C->>A: POST Live Monitoring mit Bearer Access Token
    A-->>C: Aggregierte JSON-Kennzahlen
    Note over C: Vor expiry erneuern
    C->>W: POST /v1/access_token (refresh_token)
    W-->>C: Neuer Access Token, ggf. neuer Refresh Token
    C->>A: Nächster regulärer API-Poll
```

### Schritt 1 – Authorization Request

Der OAuth-Client baut die Authorization-URL auf:

```http
GET https://webexapis.com/v1/authorize
```

| Query-Parameter | Beispiel |
|---|---|
| response_type | code |
| client_id | CLIENT_ID |
| redirect_uri | http://localhost:8765/oauth/callback |
| scope | analytics:read_all |
| state | zufällig erzeugte, nicht vorhersagbare Zeichenfolge |

Parameter werden URL-kodiert; mehrere Scopes durch Leerzeichen getrennt. Das Client Secret wird hier bewusst nicht übertragen. Der Benutzer authentifiziert sich bei Cisco und bestätigt die angeforderten Scopes. Das Passwort wird vom Collector weder abgefragt noch gespeichert.

### Schritt 2 – Callback

Der Browser leitet den vom Authorization Server gelieferten Code zum lokal laufenden OAuth Callback weiter:

```http
GET /oauth/callback?code=AUTHORIZATION_CODE&state=STATE_VALUE
```

Der Collector prüft den zurückgegebenen State, bevor er den Code akzeptiert. State bindet den Rückruf an den gestarteten Autorisierungsversuch und hilft gegen CSRF. Der Code ist kurzlebig und einmal verwendbar.

### Schritt 3 – Token Request

Serverseitiger POST, **form-urlencoded**, nicht JSON:

```http
POST https://webexapis.com/v1/access_token
Content-Type: application/x-www-form-urlencoded

grant_type=authorization_code
&client_id=CLIENT_ID
&client_secret=CLIENT_SECRET
&code=AUTHORIZATION_CODE
&redirect_uri=http%3A%2F%2Flocalhost%3A8765%2Foauth%2Fcallback
```

Nur schematische Darstellung; die Codezeilen sind in der Praxis ein URL-kodierter Request-Body.

Beispielantwort mit Platzhaltern:

```json
{
  "access_token": "ACCESS_TOKEN_A",
  "expires_in": 1209599,
  "refresh_token": "REFRESH_TOKEN_A",
  "refresh_token_expires_in": 7775082,
  "token_type": "Bearer"
}
```

Historische Cisco-Beispiele zeigen ungefähr 14 Tage für den Access Token und 90 Tage für den Refresh Token. Maßgeblich sind aber die tatsächlich erhaltenen Ablaufzeiten. Tokens können vorzeitig widerrufen werden.

### Schritt 4 – API-Zugriff

Nur der Access Token wird im Bearer-Header an die Live Monitoring API übergeben. Weder Client Secret noch Refresh Token gehören an den Ressourcen-Endpunkt.

### Schritt 5 – Refresh

Vor dem Ablauf erfolgt eine weitere form-encoded Anfrage:

```http
POST https://webexapis.com/v1/access_token
Content-Type: application/x-www-form-urlencoded

grant_type=refresh_token
&client_id=CLIENT_ID
&client_secret=CLIENT_SECRET
&refresh_token=REFRESH_TOKEN_A
```

Der neue Access Token und ggf. der neue Refresh Token werden übernommen. Alte Refresh Tokens dürfen nicht einfach weiterverwendet werden, wenn Cisco einen Ersatz ausstellt. Erneuerung benötigt normalerweise keine Interaktion des Administrators. Ein ungültiger, abgelaufener oder widerrufener Refresh Token erfordert erneute Autorisierung.

## 6. OAuth im Starterkit ausführen

Zuerst den Demo-Modus mit Ctrl+C beenden. Im selben Projektordner:

```bash
python app.py --mode live --auth oauth
```

Das Programm liest die lokale .env im Projektordner. Trage dort einmalig die Client ID und das Client Secret ein (oder lasse sie beim ersten Start abfragen, Secret verdeckt):

```dotenv
WEBEX_CLIENT_ID=
WEBEX_CLIENT_SECRET=
WEBEX_SCOPES=analytics:read_all
WEBEX_OAUTH_REDIRECT_URI=http://localhost:8765/oauth/callback
WEBEX_ACCESS_TOKEN=
WEBEX_REFRESH_TOKEN=
WEBEX_ACCESS_TOKEN_EXPIRES_AT=
WEBEX_REFRESH_TOKEN_EXPIRES_AT=
WEBEX_TOKEN_CLIENT_ID=
WEBEX_TOKEN_SCOPES=
```

Die Token- und Metadatenfelder bleiben zunächst leer. Bei einer erstmaligen Autorisierung öffnet der Collector den Browser und wartet bis zu 180 Sekunden auf den lokalen Callback. Nach dem erfolgreichen Code-Austausch schreibt er das Tokenpaar, die Ablaufzeiten (Unix-Zeit in Sekunden) und die Zuordnung zu Client und Scopes direkt in .env. Das Live-Dashboard startet wie gewohnt auf localhost:8080.

### Wiederanlauf und Refresh

Beim nächsten Start wird ein passendes Tokenpaar wiederverwendet. Ist der Access Token abgelaufen, wird mittels Refresh Token ein neuer Access Token bezogen. Der TokenManager speichert auch jedes neue Refresh Token gemeinsam mit dem Access Token, bevor der Collector es nutzt. Bei geänderten Scopes/Client ID oder abgelaufener bekannter Refresh-Laufzeit wird erneut autorisiert. Eine erzwungene neue Autorisierung ist möglich:

```bash
python app.py --mode live --auth oauth --reauthorize
```

Die .env ist eine automatisch verwaltete Datei; beim Schreiben werden Kommentare durch einen Hinweis ersetzt und Werte in JSON-kompatible doppelte Anführungszeichen gesetzt. Andere vorhandene Schlüssel bleiben erhalten. Nicht während des laufenden Collectors bearbeiten.

Optional über Umgebungsvariablen:

PowerShell:
```powershell
$env:WEBEX_CLIENT_ID = "CLIENT_ID"
$env:WEBEX_SCOPES = "analytics:read_all meeting:admin_schedule_read meeting:admin_participants_read"
python app.py --mode live --auth oauth
```

Der Client Secret wird dann weiterhin verdeckt abgefragt, sofern WEBEX_CLIENT_SECRET nicht gesetzt ist. Die Scopes müssen zur registrierten Integration passen. Ohne WEBEX_SCOPES wird nur analytics:read_all angefordert.

### Übung 2 – Refresh sichtbar demonstrieren

```bash
python app.py --mode live --auth oauth --force-refresh
```

Vor dem ersten Live-Poll wird einmal bewusst ein Refresh durchgeführt. Das Terminal zeigt den Erfolg, aber keine Tokenwerte an. Für einen reinen OAuth-Test ohne Dashboard und ohne Live-Monitoring-Aufruf:

```bash
python oauth.py --force-refresh
```

### Implementierung

- oauth.py: Authorization-URL, Loopback-Callback, State-Prüfung, Code-Austausch, TokenManager.
- app.py: ruft vor jedem Live-Poll TokenManager.get_token() auf.
- TokenManager erneuert vorbeugend vor Ablauf (bis zu 120 Sekunden beziehungsweise 10 % der Tokenlebensdauer).
- Bei einem HTTP 401 wird der Access Token intern als erneuerungsbedürftig markiert. Erst beim nächsten regulären Poll wird er refresht und erneut verwendet. Damit wird kein unmittelbarer zweiter Live-Request innerhalb einer Minute erzeugt.
- Bei Fehlern keine synthetischen Ersatzdaten. Der Collector meldet den Fehler, ältere Messungen werden als veraltet ausgewiesen.

**Sicherheitsgrenzen des Workshop-PoC:** Auf Wunsch werden Tokenpaare und Client Secret in der lokalen .env im Klartext gespeichert. Die Datei ist in .gitignore ausgeschlossen. Atomarer Dateiersatz und POSIX-Modus 0600 schützen vor einem teilweise geschriebenen Tokenpaar und fremdem Dateizugriff auf Unix; unter Windows gelten die lokalen ACLs. Das ist keine Verschlüsselung. Keine gefüllte .env archivieren, teilen, hochladen oder in Git übernehmen. Das Paket enthält nur leere Zugangsdatenfelder. Die .env.lock verhindert parallele schreibende OAuth-Prozesse im selben Projektordner. Nach hartem Abbruch darf eine verbliebene Sperrdatei erst gelöscht werden, wenn alle OAuth-Prozesse beendet sind. Bei einem Schreibfehler wird nicht still weitergearbeitet. Diese klassische Confidential-Client-Demo nutzt State und Client Secret, implementiert aber kein PKCE. Für unbeaufsichtigten Produktivbetrieb sind Secret Manager, verschlüsselte persistente Tokenhaltung, koordinierte Refreshes, PKCE sofern unterstützt, HTTPS, Wiederanlauf und Widerrufsbehandlung einzuplanen. Eine Webex Service App ist für nicht-benutzergebundene Automatisierung häufig das geeignetere Modell; die Kompatibilität der konkreten API und Scopes mit dieser App-Art muss geprüft werden.

### Alternative manueller Access Token

PowerShell (bei Eingabe sichtbar; nicht während Bildschirmfreigabe eingeben):

```powershell
$env:WEBEX_ACCESS_TOKEN = Read-Host "Webex Access Token"
python app.py --mode live
```

Hier gibt es keinen automatischen Refresh. Alternativ WEBEX_ACCESS_TOKEN in der lokalen .env setzen; für die automatische Erneuerung immer --auth oauth verwenden.

## 7. API unabhängig von der Oberfläche ausprobieren

Stoppe zunächst das Live-Polling, um das organisationsweite Limit nicht mit zusätzlichen Probes zu verletzen.

```bash
python webex_api.py live --auth oauth
python webex_api.py meetings host@example.com --auth oauth
python webex_api.py participants MEETING_INSTANCE_ID --auth oauth
python webex_api.py quality MEETING_INSTANCE_ID --auth oauth
python webex_api.py devices --auth oauth
python webex_api.py status
```

OAuth-Probes können das Tokenpaar aus .env wiederverwenden. Vorher den Dashboard-Prozess stoppen, da nur ein OAuth-Prozess die Datei verwalten darf. Mit WEBEX_ACCESS_TOKEN sind die privaten Probes weiterhin ohne --auth oauth nutzbar. Es wird nur eine Antwortseite gelesen. Roh-JSON kann personenbezogene Daten enthalten. Nicht ungeprüft auf dem Beamer anzeigen oder in Logs/Repositories speichern.

| HTTP Status | Bedeutung / Maßnahme |
|---|---|
| 200 | Antwortschema und Werte prüfen |
| 400 | Request-Body, Site-Filter, Parameter prüfen |
| 401 | Token ungültig/abgelaufen; OAuth-Erneuerung oder neu autorisieren |
| 403 | Scopes, Admin-Rolle, Tenant-Zugehörigkeit und Pro Pack prüfen; Refresh erweitert keine Rechte |
| 429 | Rate Limit: Retry-After respektieren, keine parallelen Poller |
| 5xx | API-/Netzwerkfehler; kein Messwert als null interpretieren |
| OAuth invalid_grant | Code/Refresh Token abgelaufen, ungültig oder widerrufen: neu autorisieren |
| OAuth invalid_client | Client ID, Client Secret, Integration und Konfiguration überprüfen |

**Dokumentiertes Live API Limit: maximal ein Aufruf pro Minute je Kundenorganisation.** Auch andere Anwendungen oder manuelle Tests können das Limit verbrauchen.

## 8. Weitere Workshop-Schritte

| Zeit | Arbeitsschritt |
|---|---|
| 09:00–09:30 | Starterkit starten, Normal/Peak/Degraded |
| 09:30–10:15 | Zabbix Receiver, Item Keys, TCP Sender |
| 10:15–10:30 | Pause |
| 10:30–11:45 | Integration registrieren, OAuth Code und Refresh demonstrieren |
| 11:45–12:15 | Live API JSON, Mapping, Dashboard |
| 12:15–13:00 | Mittagspause |
| 13:00–14:00 | Testmeeting mit mehreren Teilnehmern; Qualitätsdaten-Probes |
| 14:00–14:15 | Pause |
| 14:15–15:00 | Verfügbare zusätzliche Messwerte evaluieren, optional Webhooks |
| 15:00–15:30 | Ergebnis und Übergabe an späteren echten Zabbix |

Abnahme: Offline-Simulation startet zuverlässig; Sender-Pakete sichtbar; Peaks und Störungen reproduzierbar; wenn Tenant, Lizenz und Berechtigungen bereitstehen, Login/Refresh und Live-Daten vorführen.

## 9. Projektdateien und Tests

| Datei | Aufgabe |
|---|---|
| app.py | Start, Polling, Dashboard-HTTP, Webhook-Empfang |
| oauth.py | OAuth Authorization Code und Refresh |
| env_store.py | .env lesen, atomar schreiben und sperren |
| .env / .env.example | Leere lokale Credential-Vorlagen |
| .gitignore | Schließt echte .env und temporäre Dateien aus |
| webex_api.py | REST API-Client und CLI-Probes |
| collector.py | Simulator, Normalisierung und Zuordnung |
| zabbix_sender.py | Tatsächlicher ZBXD TCP-Transport |
| mock_zabbix.py | Testempfänger mit flüchtiger Historie |
| webhook_receiver.py | Optionale lokale signierte Events |
| simulate_webhooks.py | Demo-Events |
| config.json | Ports, Polling und Site |
| static/dashboard.html | Monitoring-Oberfläche |
| items.md | Item-Katalog für spätere Übernahme |
| tests/ | Offline-Tests |

```bash
python -m unittest discover -s tests -v
```

24 automatisierte Tests einschließlich OAuth-Code-Parameter, State-Prüfung, Refresh, Tokenrotation, Fehlerbehandlung, 401-Verhalten, .env-Roundtrip, Neustart, Sperre und Schreibfehler bestanden. OAuth-Requests werden in diesen Tests simuliert; keine tatsächliche Cisco-Anmeldung oder produktive Zabbix-Anbindung wurde durchgeführt. Kein importfertiges Zabbix-Template enthalten.

## 10. Quellen und Referenzen

1. [Cisco – Live Monitoring API](https://developer.webex.com/admin/docs/api/v1/live-monitoring)
2. [Cisco – Webex Admin Changelog: 21.01.2026](https://developer.webex.com/admin/docs/api/changelog/webex-admin)
3. [Live Monitoring OpenAPI-Spiegel: Request/Response](https://apis.io/apis/webex/webex-live-monitoring-api/)
4. [Cisco – Troubleshooting und Live Meetings](https://help.webex.com/article/ni3wlvw)
5. [Cisco – Webex Meetings Authentication](https://developer.webex.com/meeting/docs/authentication)
6. [Cisco – Webex Integrations](https://developer.webex.com/admin/docs/integrations)
7. [Cisco – Lokales OAuth-Beispiel](https://developer.webex.com/docs/run-an-oauth-integration)
8. [Cisco – OAuth Token-Lebensdauer (Beispiel)](https://developer.webex.com/docs/understanding-oauth-flow-of-webex-integration)
9. [Cisco – Meetings Scopes und Rollen](https://developer.webex.com/meeting/docs/meetings)
10. [Cisco – Meeting Qualities API](https://developer.webex.com/meeting/docs/api/v1/meeting-qualities)
11. [Cisco – Service Apps](https://developer.webex.com/admin/docs/service-apps)
12. [Cisco – Devices API](https://developer.webex.com/devices/docs/api/v1/devices)
13. [Cisco DevNet – Video Mesh API Client](https://github.com/CiscoDevNet/video-mesh-api-client)
14. [Zabbix – Sender Protocol](https://www.zabbix.com/documentation/current/en/manual/concepts/sender/sender_protocol)


## Workshop-Fallback v0.4

Siehe WORKSHOP-FALLBACK.md für den Entscheidungsbaum, Preflight, ngrok, den getrennten Webhook-Receiver, den Event-Modus und die Offline-OAuth-Übung.
