# kicktipp-bot

Setzt automatisch Tipps bei [Kicktipp](https://www.kicktipp.de) auf Basis der Quoten von Buchmachern. Im empfohlenen Docker-Betrieb meldest du dich einmal im sichtbaren Browser an; der Bot verwendet anschließend dieselbe Sitzung für seine regelmäßigen Läufe.

## Schnellstart

### Docker Compose (empfohlen)

```bash
# 1. docker-compose.yaml herunterladen oder aus dem Repo übernehmen
# 2. config.json nur anlegen, falls sie noch nicht existiert
test -f config.json || echo '{}' > config.json

# 3. Eigenes VNC-Passwort setzen (genau 8 zufällige Zeichen)
read -r -s -p "VNC-Passwort: " BROWSER_VNC_PASSWORD; echo
export BROWSER_VNC_PASSWORD

# 4. Images laden und starten
docker compose pull
docker compose up -d

# 5. Config UI öffnen
open http://localhost:8000
```

Das VNC-Passwort für spätere Starts auch in Dockges Umgebungsvariablen bzw.
der lokalen `.env` hinterlegen. Es wird nicht in der Config UI gespeichert.

### Manuelle Anmeldung im Docker-Browser

1. In der Config UI den **Gruppennamen** speichern. E-Mail und Passwort sind im
   interaktiven Modus optional; du gibst sie direkt auf der Kicktipp-Seite ein.
2. Unter Zugangsdaten **Login öffnen / prüfen**, dann **Browser öffnen** wählen.
3. noVNC mit deinem VNC-Passwort verbinden und bei Kicktipp anmelden. Eine
   Sicherheitsprüfung bei Bedarf selbst bestätigen.
4. In der Config UI **Anmeldung bestätigen** klicken. Erst nach Überprüfung
   der Sitzung auf der Profilseite wird der Bot fortgesetzt.

Der Browser läuft sichtbar im zweiten Container, nicht headless. Die Sitzung
bleibt zwischen Läufen erhalten; ein Keepalive verhindert den Selenium-
Leerlauf-Timeout. Das Volume `browser-profile` speichert das Browserprofil
einschließlich Cookies über Container-Neustarts hinweg. `docker compose down -v`
würde dieses Profil löschen; für normale Updates nur `pull` und `up -d` verwenden.

Bei einer abgelaufenen Anmeldung zeigt die UI **Anmeldung erforderlich**.
Automatische Läufe pausieren ohne wiederholte Loginversuche. Falls Pushover
konfiguriert und Dry-Run ausgeschaltet ist, erhältst du einmal pro erforderlicher
Anmeldung eine Benachrichtigung. Nach erneutem Login auf **Anmeldung bestätigen**
klicken. **Jetzt ausführen** prüft die Sitzung ebenfalls einmal erneut.

Kicktipp bestimmt die Sitzungsdauer. Auch ein gespeichertes Profil garantiert
keine Anmeldung für Wochen oder Monate; insbesondere Sitzungscookies können
bei einem Browser-Neustart ungültig werden. Cloudflare wird nicht umgangen.

### Sicherer Browserzugriff

noVNC ist standardmäßig **nur an `127.0.0.1:7900` des Docker-Hosts** gebunden.
Von einem anderen Rechner beispielsweise einen SSH-Tunnel verwenden:

```bash
ssh -L 8000:127.0.0.1:8000 -L 7900:127.0.0.1:7900 root@docker-host
```

Danach die Config UI unter `http://localhost:8000` und den Browser unter
`http://localhost:7900` öffnen. Der Button **Browser öffnen** verwendet dieselbe
Adresse wie die UI, aber Port 7900.

Alternativ `BROWSER_BIND_ADDRESS` auf die LAN-IP des Docker-Hosts setzen.
Nur in einem vertrauenswürdigen LAN/VPN nutzen: Die Config UI hat keine eigene
Anmeldung und noVNC hat ohne TLS keine verschlüsselte Verbindung. Keinen der
Ports öffentlich freigeben. Selenium-Port 4444 wird absichtlich nicht am Host
veröffentlicht. VNC berücksichtigt nur die ersten acht Passwortzeichen.
Browserprofil und Backups enthalten Zugangssitzungen und müssen wie Passwörter
geschützt werden.

**Migration:** Eine bisherige Compose-Datei mit nur einem Bot-Container muss
durch die neue [docker-compose.yaml](docker-compose.yaml) ersetzt bzw. um den
Browser-Service, das Volume und `KICKTIPP_BROWSER_URL` ergänzt werden. Nur das
Bot-Image zu aktualisieren aktiviert den interaktiven Modus noch nicht.

### Docker ohne interaktiven Browser (bisheriger Headless-Modus)

```bash
docker pull ghcr.io/niklasbraune/kicktipp-bot:latest

docker run -d \
  --name kicktipp-bot \
  --platform linux/amd64 \
  -p 8000:8000 \
  --shm-size=2g \
  -v "$(pwd)/config.json:/app/config.json" \
  ghcr.io/niklasbraune/kicktipp-bot:latest \
  python run.py --headless --config-ui
```

Das Image wird bei jedem Push auf `main` automatisch via GitHub Actions gebaut und nach [GitHub Container Registry](https://ghcr.io) gepusht.

## Config UI

Nach dem Start erreichbar unter **http://\<host\>:8000**

| Bereich | Beschreibung |
| --- | --- |
| **Zugangsdaten** | Gruppenname, Browser-/Login-Steuerung; E-Mail und Passwort für lokalen Headless-Modus |
| **Zeitsteuerung** | Intervall und Vorlaufzeit bis Spielbeginn |
| **Verhalten & Schema** | Tippstrategie, Dry‑Run, Submit‑Blocker |
| **Benachrichtigungen** | Pushover-Konfiguration |

Steuerelemente in der Topbar:

| Element | Funktion |
| --- | --- |
| Status-Pill | Zeigt aktuellen Zustand: Läuft / Wartet / Pausiert / Anmeldung erforderlich / Fehler |
| **Pausieren / Fortsetzen** | Bot anhalten und wieder starten, ohne Container-Neustart |
| **Jetzt ausführen** | Sofortlauf – bricht aktuellen Schlaf-Zyklus ab |
| Countdown | Zeigt an, wann der nächste Lauf geplant ist |
| **Letzte Tipps** | Tabelle mit Ergebnissen des letzten Laufs |
| Dark/Light-Toggle | Manueller Theme-Wechsel (☀ / ☽) |

## Umgebungsvariablen

| Variable | Beschreibung | Beispiel | Pflicht |
| --- | --- | --- | --- |
| `KICKTIPP_EMAIL` | Login-E-Mail (nur Headless-Modus erforderlich) | `email@example.com` | ohne Browser-Service |
| `KICKTIPP_PASSWORD` | Passwort (nur Headless-Modus erforderlich) | `geheim` | ohne Browser-Service |
| `KICKTIPP_NAME_OF_COMPETITION` | Gruppenname der Tipp-Runde | `meinefussballtruppe` | ✅ |
| `KICKTIPP_BROWSER_URL` | Selenium-Adresse; aktiviert persistenten, interaktiven Browser | `http://browser:4444` | im Compose gesetzt |
| `BROWSER_VNC_PASSWORD` | Eigenes VNC-Passwort, genau 8 zufällige Zeichen | – | im Compose erforderlich |
| `BROWSER_BIND_ADDRESS` | Host-Adresse für noVNC | `127.0.0.1` | – |
| `KICKTIPP_HOURS_UNTIL_GAME` | Tippt Spiele, die in X Stunden starten | `24` | – |
| `KICKTIPP_RUN_EVERY_X_MINUTES` | Intervall zwischen Bot-Läufen (Minuten) | `60` | – |
| `OVERWRITE_TIPS` | Bereits gesetzte Tipps überschreiben | `false` | – |
| `DRY_RUN` | Kein Absenden von Tipps oder Benachrichtigungen | `false` | – |
| `SUBMIT_BLOCKER` | Tipps eintragen, aber nicht absenden | `false` | – |
| `TIP_SCHEMA` | Tipp-Schema (siehe unten) | `balanced` | – |
| `TZ` | Zeitzone des Containers | `Europe/Berlin` | – |
| `PUSHOVER_USER_KEY` | Pushover User Key | – | – |
| `PUSHOVER_API_TOKEN` | Pushover API Token | – | – |
| `PUSHOVER_DEVICE` | Pushover Zielgerät (optional) | `iphone` | – |
| `PUSHOVER_PRIORITY` | Pushover Priorität (optional) | `0` | – |
| `PUSHOVER_SOUND` | Pushover Sound (optional) | `pushover` | – |

Die fachlichen Bot-Einstellungen können alternativ über die Config UI gesetzt
und gespeichert werden. Browser-Adresse, VNC-Passwort und Bind-Adresse sind
Infrastruktureinstellungen und werden nur über die Umgebung/Compose gesetzt.

## Tipp-Schemas

| Schema | Beschreibung |
| --- | --- |
| `balanced` | Ausgewogenes Schema (Standard) |
| `conservative` | Defensiv, niedrige Ergebnisse |
| `drawish` | Favorisiert Unentschieden |
| `aggressive` | Torreich, mehr Zufallskomponente |
| `optimized` | Datenbasiert – kalibriert auf historische 2. Bundesliga-Daten |
| `worldcup2026` | **Poisson-Modell**, kalibriert auf WM 2018 + 2022 (~2,65 Tore/Spiel, kein Heimvorteil) |

Das `worldcup2026`-Schema berechnet das wahrscheinlichste Ergebnis auf Basis einer Poisson-Verteilung: Quoten → implizite Wahrscheinlichkeiten → erwartete Torraten → wahrscheinlichstes Ergebnis aus einem 6×6-Scoringtable.

## Benachrichtigungen

Sobald der Bot Tipps gesetzt hat, kann eine Push-Benachrichtigung via [Pushover](https://pushover.net) gesendet werden. `PUSHOVER_USER_KEY` und `PUSHOVER_API_TOKEN` sind dafür erforderlich. Die Funktion lässt sich direkt in der Config UI testen.

## Entwicklung

### Login und Sicherheitsprüfung

Die Kicktipp-Loginseite verwendet Cloudflare Turnstile. Im bisherigen lokalen
Headless-Modus wartet der Bot vor dem
Absenden des Loginformulars bis zu 30 Sekunden auf den erfolgreichen Abschluss
der automatischen Sicherheitsprüfung. Ohne Bestätigung wird das Formular nicht
abgesendet; der Login-Test zeigt die Ursache an und schreibt sie ins Log.

Falls Kicktipp eine manuelle Bestätigung verlangt oder automatisierte Zugriffe
blockiert, ist ein unbeaufsichtigter Headless-Login nicht möglich. Die Prüfung
wird nicht umgangen. Prüfe in diesem Fall die Anmeldung direkt bei Kicktipp in
einem normalen Browser; eine dort erfolgreiche Anmeldung bestätigt allerdings
nicht, dass die Prüfung auch im Bot-Browser erfolgreich sein wird.

### Lokal ausführen

```bash
# Abhängigkeiten installieren
pip install -r requirements.txt -r requirements-dev.txt

# Tests ausführen (ohne Container-Tests)
pytest tests/ -v -m "not e2e"

# Bot lokal starten (mit Config UI)
python run.py --config-ui
```

Die CI führt zusätzlich echte Chromium-/noVNC-Integrationstests aus: manueller
Test-Login, mehrere Läufe mit derselben Sitzung, Keepalive über den Grid-Timeout
hinaus, Cookie-Erhalt nach Browser-/Container-Neustart und Passwortpflicht für
noVNC. Dafür wird eine kontrollierte Testseite verwendet, kein echtes
Kicktipp-Konto. Lokal benötigen diese Tests einen separaten Selenium-Container
mit 45 Sekunden Session-Timeout, `KICKTIPP_TEST_BROWSER_URL` und
`KICKTIPP_TEST_NOVNC_URL`; optional aktiviert `KICKTIPP_TEST_BROWSER_CONTAINER`
den Container-Neustarttest. Ausführung:

```bash
pytest tests/test_e2e_container.py -v -k "interactive_browser or novnc"
```

## Verwandte Projekte

- [antonengelhardt/kicktipp-bot](https://github.com/antonengelhardt/kicktipp-bot) – Ursprüngliches Projekt, auf dem dieser Fork basiert
- [kicktipp-bot-serverless](https://github.com/tbrodbeck/kicktipp-bot-serverless) – Playwright statt Selenium, läuft als einmaliger Job (z. B. via Cron)
