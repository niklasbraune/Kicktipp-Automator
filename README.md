# kicktipp-bot

Setzt automatisch Tipps bei [Kicktipp](https://www.kicktipp.de) auf Basis der Quoten von Buchmachern. Der Desktop-Modus verwendet deine vorhandene Anmeldung im normalen Chromium-/Brave-Browser. Alternativ bleibt der sichtbare Docker-Browser verfügbar.

## Schnellstart

### Normalen Desktop-Browser verwenden (empfohlen bei Cloudflare-Problemen)

Der Server plant die Läufe und berechnet die Tipps. Die Browser-Erweiterung
liest Spiele und Quoten und speichert die Tipps in einem eigenen Tab deines
bereits angemeldeten Browserprofils. Keine Cookies werden exportiert und
kein Kicktipp-Passwort wird an den Server übertragen.

1. Die bisherige Compose durch
   [docker-compose.desktop.yaml](docker-compose.desktop.yaml) ersetzen.
   `KICKTIPP_BROWSER_URL`, `depends_on: browser` und der Browser-Service sind
   für diesen Modus nicht erforderlich. Vorhandene `config.json` behalten;
   ein noch vorhandenes Browserprofil-Volume muss nicht gelöscht werden.
2. Ein eigenes Token erzeugen, beispielsweise mit
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
   Das Ergebnis als `KICKTIPP_DESKTOP_TOKEN` in Dockges Umgebungsvariablen
   bzw. einer privaten lokalen `.env` hinterlegen. Nicht ins Repo aufnehmen.
3. Images aktualisieren und den Desktop-Stack starten:

   ```bash
   docker compose -f docker-compose.desktop.yaml pull
   docker compose -f docker-compose.desktop.yaml up -d --remove-orphans
   ```

   In Dockge heißt die ersetzte Datei normalerweise `compose.yaml`; dort
   entsprechend über die Oberfläche neu bereitstellen.
4. Unter `http://<docker-host>:8000` den Gruppennamen und die gewünschten
   Bot-Einstellungen speichern. **Desktop-Erweiterung herunterladen** wählen,
   ZIP entpacken und in deinem normalen Chromium-/Brave-Profil installieren:
   `chrome://extensions` bzw. `brave://extensions`, Entwicklermodus aktivieren,
   **Entpackte Erweiterung laden** und den entpackten Ordner auswählen.
   Chrome ab Version 116; Firefox/Safari werden nicht unterstützt.
5. Über das Erweiterungssymbol die Bot-Adresse, beispielsweise
   `http://192.168.0.100:8000`, und dein Token eingeben, dann verbinden.
   Den angefragten Zugriff auf deinen Bot erlauben. Bei Brave gegebenenfalls
   ausdrücklich den Zugriff auf das lokale Netzwerk erlauben.
6. Im selben Browserprofil bei Kicktipp angemeldet bleiben. **Jetzt ausführen**
   in der Bot-UI oder **Status pruefen** in der Erweiterung verwenden.

**Der Desktop-PC und dieser Browser müssen laufen und wach bleiben.**
Die Erweiterung fragt ungefähr alle 30 Sekunden nach Aufträgen; der Server
wartet höchstens zehn Minuten auf einen Auftrag. Ein Offline-Browser wird
sichtbar angezeigt und führt nicht zu einer angeblich erfolgreichen Tippabgabe.
Ein im Browser geschlossener Bot-Tab wird beim nächsten Auftrag neu angelegt.

Cloudflare wird nicht umgangen. Deine normale Anmeldung verbessert die
Ausgangslage, garantiert aber keine dauerhafte Sitzung oder das Ausbleiben
neuer Prüfungen. Bei einer Prüfung, abgelaufenen Anmeldung oder unklaren
Speicherung pausiert der Bot. Im **Bot-Tab** anmelden bzw. manuell prüfen,
dann in der Erweiterung **Nach manueller Pruefung fortsetzen** wählen.
Bei unklarer Speicherung zuerst die tatsächlich gespeicherten Tipps prüfen:
Eine unterbrochene Abgabe wird nicht blind erneut abgesendet.

**Dry-Run und Submit-Blocker** füllen nur Entwürfe, ohne Speicherung und ohne
Tipp-Benachrichtigung. Ungespeicherte Eingaben werden beim nächsten Auftrag
nicht verworfen. Entwürfe bewusst manuell speichern oder durch Neuladen
verwerfen, anschließend über die Erweiterung fortsetzen.
Bereits gesetzte Tipps (auch `0:0`) bleiben ohne `OVERWRITE_TIPS` erhalten;
begonnene und außerhalb der Vorlaufzeit liegende Spiele werden übersprungen.
Nach dem Absenden prüft die Erweiterung die Werte auf einer frisch geladenen
Seite, bevor der Server einen Erfolg meldet.

Das Token wird nur im lokalen Erweiterungsspeicher gespeichert und nur an die
konfigurierte Bot-Adresse gesendet, nicht an Kicktipp oder im Download.
Es erlaubt die Steuerung des Desktop-Bots und muss geheim bleiben. Für Zugriff
außerhalb eines vertrauenswürdigen LAN/VPN HTTPS verwenden; die Config UI
selbst hat weiterhin keine Anmeldung und darf nicht öffentlich erreichbar sein.
Nach Änderungen an der Erweiterung ZIP erneut entpacken und sie auf der
Erweiterungsseite neu laden. Ein Token-Wechsel erfordert auch ein Update in
der Erweiterung und einen Container-Neustart.

### Docker Compose mit separatem Browser (Alternative)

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
| **Zugangsdaten** | Gruppenname, Erweiterungsdownload bzw. Browser-/Login-Steuerung; E-Mail und Passwort für lokalen Headless-Modus |
| **Zeitsteuerung** | Intervall und Vorlaufzeit bis Spielbeginn |
| **Verhalten & Schema** | Tippstrategie, Dry‑Run, Submit‑Blocker |
| **Benachrichtigungen** | Pushover-Konfiguration |

Steuerelemente in der Topbar:

| Element | Funktion |
| --- | --- |
| Status-Pill | Zeigt aktuellen Zustand, einschließlich Desktop offline / Desktop prüfen |
| **Pausieren / Fortsetzen** | Bot anhalten und wieder starten, ohne Container-Neustart |
| **Jetzt ausführen** | Sofortlauf – bricht aktuellen Schlaf-Zyklus ab |
| Countdown | Zeigt an, wann der nächste Lauf geplant ist |
| **Letzte Tipps** | Tabelle mit Ergebnissen des letzten Laufs |
| Dark/Light-Toggle | Manueller Theme-Wechsel (☀ / ☽) |

## Umgebungsvariablen

| Variable | Beschreibung | Beispiel | Pflicht |
| --- | --- | --- | --- |
| `KICKTIPP_EMAIL` | Login-E-Mail (nur Headless-Modus erforderlich) | `email@example.com` | nur Selenium ohne Browser-Service |
| `KICKTIPP_PASSWORD` | Passwort (nur Headless-Modus erforderlich) | `geheim` | nur Selenium ohne Browser-Service |
| `KICKTIPP_NAME_OF_COMPETITION` | Gruppenname der Tipp-Runde | `meinefussballtruppe` | ✅ |
| `KICKTIPP_EXECUTION_MODE` | `desktop` für Erweiterung, sonst `selenium` (Standard) | `desktop` | im Desktop-Compose gesetzt |
| `KICKTIPP_DESKTOP_TOKEN` | Eigenes geheimes Token, 32–128 Zeichen aus Buchstaben, Ziffern, `_` und `-` | – | im Desktop-Modus |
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
Das gilt auch für Ausführungsmodus und Desktop-Token.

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
node --test tests/desktop_extension.test.js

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

Die Desktop-Tests laden zusätzlich die echte Erweiterung in Chromium und
prüfen die gemeinsame Anmeldung, verzögert geladene Quoten, normale Speicherung,
Dry-Run, Submit-Blocker, den Schutz manueller Entwürfe und abgelehnte Speicherungen.
Die Testkopie verweist ausschließlich auf eine lokale Fixture statt auf Kicktipp.
Benötigt `KICKTIPP_TEST_BROWSER_URL` und `KICKTIPP_TEST_BROWSER_CONTAINER`:

```bash
pytest tests/test_desktop_extension_browser.py -v
```

## Verwandte Projekte

- [antonengelhardt/kicktipp-bot](https://github.com/antonengelhardt/kicktipp-bot) – Ursprüngliches Projekt, auf dem dieser Fork basiert
- [kicktipp-bot-serverless](https://github.com/tbrodbeck/kicktipp-bot-serverless) – Playwright statt Selenium, läuft als einmaliger Job (z. B. via Cron)
