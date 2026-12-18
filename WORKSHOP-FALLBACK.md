# Workshop: Fallback- und Preflight-Plan v0.4

## Vor dem Kundentermin
- ZIP in **einen neuen Ordner** entpacken; eine bereits gefüllte .env nicht überschreiben.
- Python 3.10+ prüfen; Code benötigt keine zusätzlichen Python-Pakete.
- `python preflight.py`: lokale Ports 8080, 10051, 8765, 8766, ngrok und Credential-Konfiguration prüfen. Gibt keine Token aus.
- `python app.py` starten, Dashboard http://127.0.0.1:8080 öffnen, Normal/Peak/Degraded ausprobieren.
- `python oauth_demo.py` ausführen. Offline-Modell simuliert Autorisierung/State, Code-Austausch, Refresh-Token-Rotation und Wiederanlauf. Kein Browser, kein HTTP-Server, kein Webex-Login und keine echten Credentials. Eine temporäre .env wird automatisch gelöscht, Projekt-.env bleibt unangetastet.
- Kunden-Full-Admin, Pro Pack, Integration (Client ID/Secret), gewünschte Scopes, Einwilligung, Proxy/Firewall, Netzwerk und genehmigte externe Dienste vorab klären.
- OAuth-Callback optional schon im Kundentenant registrieren: http://localhost:8765/oauth/callback.
- Falls ngrok vorgesehen: vorab installieren/autorisierten Account konfigurieren, URL/Erreichbarkeit und Richtlinien des Kunden klären. ngrok ist optional, nicht erforderlich für lokale OAuth-Autorisierung.
- Keine Kunden-Credentials in ZIP, Chat, Git oder Beamer-Ausgaben.

## Entscheidungsbaum

| Zustand | Betriebsart / Befehl | Was kann gezeigt werden? |
|---|---|---|
| Pro Pack, Scope und interner Admin verfügbar | python app.py --mode live --auth oauth | Echte Live-Aggregate und Qualität |
| Browser-Redirect über Localhost nicht möglich (z. B. anderer Client) | OAuth über genehmigten ngrok-Tunnel | Echte Autorisierung mit öffentlichem Callback |
| Pro Pack fehlt, aber Meetings/Participant-Webhooks zulässig | python app.py --mode events | Seit Start beobachtete Sessions, kein Qualitätswert |
| Nur manuell bereitgestellter Access Token | python app.py --mode live | Echte API-Daten, kein automatischer Refresh in diesem Modus |
| Webex/Internet/Scope/Consent nicht verfügbar | python app.py | Vollständig lokale synthetische Monitoring-Demo |
| OAuth nicht verfügbar | python oauth_demo.py | Offline-Modell von Code, State, Refresh und Persistenz |
| Zabbix fehlt | in allen Modi lokaler Mock Trapper | Tatsächliche ZBXD-Pakete auf TCP 10051 |

Wechsel der Betriebsart ist ausdrücklich manuell. Bei Live-API-Fehler werden keine künstlichen Daten in den Live-Modus eingeschleust.

## A. OAuth über Localhost
In .env:
```dotenv
WEBEX_OAUTH_REDIRECT_URI=http://localhost:8765/oauth/callback
WEBEX_SCOPES=analytics:read_all
```

```bash
python app.py --mode live --auth oauth
```

Bei bestehender Autorisierung werden gespeicherte Tokens verwendet. `--force-refresh` demonstriert eine echte Erneuerung. `--reauthorize` erzwingt dagegen eine neue Browser-Anmeldung.

## B. OAuth über ngrok (nur falls benötigt und Kundenvorgaben erlauben)

In einem separaten Terminal:
```bash
ngrok http 8765
```

Die exakte vom ngrok-Agent bereitgestellte HTTPS-Adresse mit Path /oauth/callback als Redirect URI in der Webex Integration registrieren. In .env z. B.:

```dotenv
WEBEX_OAUTH_REDIRECT_URI=https://example.ngrok-free.app/oauth/callback
```

URL ist nur ein Platzhalter. Code-Exchange verwendet exakt dieselbe URI wie der Authorization-Request. Der Python-Callback lauscht weiterhin ausschließlich auf 127.0.0.1:8765 und prüft State.

```bash
python app.py --mode live --auth oauth --reauthorize
```

ngrok ist Transport, kein OAuth-Provider. Bei realem Callback ist der Authorization Code kurzzeitig über einen Drittanbieter-Tunnel sichtbar; Tunnel nur mit Genehmigung des Kunden nutzen, Request-Inspection/Logging für den sensiblen Callback soweit möglich deaktivieren, Codes nicht im Inspector zeigen. Den Tunnel nach Abschluss schließen. Wenn ngrok nicht zulässig ist, Localhost verwenden.

## C. Webhook-Empfang getrennt vom Dashboard

In .env ein eigenes, zufälliges WEBEX_WEBHOOK_SECRET setzen. Einen Beispielwert nur bei lokaler Simulation verwenden; echte Webhook-Registrierungen mit identischem, ausreichend starkem Secret.

```bash
python app.py --mode events
```

Port 8766 ist ausschließlich der signierte Webhook-Receiver. /api/state, /api/scenario und Dashboard liefern dort keinen Zugriff. Receiver zeigt beobachtete Meetings/Teilnehmer-Sessions, keine vollständigen Org-Zahlen, keine Qualitätsklassifizierung. Event-Herkunft kann real oder simuliert sein; nicht mischen, ggf. neu starten.

Lokaler Test in einem zweiten Terminal mit gleichen .env-Einstellungen:
```bash
python simulate_webhooks.py
```

Für echte Webex-Events (nur mit genehmigter Cloud-Anbindung):
```bash
ngrok http 8766
```

Im Webex Developer Portal oder Postman registrieren:
```http
POST https://webexapis.com/v1/webhooks
Authorization: Bearer <TOKEN>
Content-Type: application/json
```
```json
{
  "name": "Workshop Meetings",
  "targetUrl": "https://example.ngrok-free.app/webhook",
  "resource": "meetings",
  "event": "all",
  "ownedBy": "org",
  "secret": "<WEBHOOK_SECRET>"
}
```

Zweiten Webhook mit name "Workshop Participants" und resource "meetingParticipants" registrieren. Dazu Full Admin und entsprechend registrierte/erneut autorisierte Scopes:
```dotenv
WEBEX_SCOPES=analytics:read_all meeting:admin_schedule_read meeting:admin_participants_read
```
Für reinen Event-Modus ohne Analytics kann nur die erforderliche Meeting-/Participant-Scope-Kombination autorisiert werden. Auth mit `python oauth.py --reauthorize`, danach Events-Modus separat starten. Kein Pro Pack für die Offline-Simulation; tatsächliche Webhook-Rechte und Lizenzbedingungen im Tenant prüfen. Keine automatische Erstellung produktiver Webhooks im Kit. IDs der erstellten Webhooks notieren und nach dem Workshop über DELETE /v1/webhooks/{webhookId} entfernen. Bei 403 Admin/Scopes prüfen. Webhook-Signatur (X-Spark-Signature) und Event-Schema vor Einsatz in einem realen Tenant validieren. Der lokale Receiver ist keine gehärtete Produktionsanwendung.

**Nie ngrok auf Port 8080 (Dashboard mit Daten) oder 10051 (Mock Trapper) richten.**

## D. Störung / Zeit sparen
- OAuth 401/invalid_grant: --reauthorize, Redirect und Client Secret kontrollieren. Kein Token ausgeben.
- 403 bei Live: Pro Pack, analytics:read_all, interne Admin-Rolle, richtige Organisation prüfen.
- 429: mindestens ein Aufruf pro Minute je Kundenorganisation, keine parallelen Live-Probes.
- Port belegt: Dashboard/Mock/Webhook-Ports in config.json ändern. OAuth-Callback nutzt in v0.4 fest den lokalen Port 8765, diesen freigeben.
- .env.lock: erst laufende OAuth-Prozesse beenden; stale lock nur dann manuell entfernen.
- ngrok nicht erlaubt / nicht installiert: Localhost OAuth oder synthetische Webhooks.
- Spätestens 11:45 Uhr bei nicht lösbarem Tenant-Problem auf Demo umsteigen, nachvollziehbare Ergebnisse zeigen und offenen Kundentest dokumentieren.

## E. Grenzen
Die Offline-OAuth-Übung ist ein In-Process-Modell mit synthetischen Code-/Token-Antworten, kein OAuth-Netzwerkserver. Lokale HTTP-/TCP-Datenpfade und die OAuth-Logik sind getestet. Reale Webex-Authentifizierung, ngrok-End-to-End, tatsächliche Cisco-Webhook-Zustellung und echter Zabbix Server sind nicht getestet. Kein produktionsreifes System; Token in .env bleiben Klartext. Keine automatische Datenmischung, kein versteckter Fallback.
