# kicktipp-bot

Setzt automatisch Tipps bei [Kicktipp](https://www.kicktipp.de) auf Basis der Quoten von Buchmachern. Der Bot läuft headless mit Selenium, loggt sich automatisch ein und trägt Tipps regelmäßig ein.

## Schnellstart

### Docker Compose (empfohlen)

```bash
# 1. docker-compose.yaml herunterladen oder aus dem Repo übernehmen
# 2. Leere config.json anlegen
echo '{}' > config.json

# 3. Image laden und starten
docker compose up -d

# 4. Config UI öffnen
open http://localhost:8000
```

### Docker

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
| **Zugangsdaten** | Kicktipp E‑Mail, Passwort, Gruppenname |
| **Zeitsteuerung** | Intervall und Vorlaufzeit bis Spielbeginn |
| **Verhalten & Schema** | Tippstrategie, Dry‑Run, Submit‑Blocker |
| **Benachrichtigungen** | Pushover-Konfiguration |

Steuerelemente in der Topbar:

| Element | Funktion |
| --- | --- |
| Status-Pill | Zeigt aktuellen Zustand: Läuft / Wartet / Pausiert / Fehler |
| **Pausieren / Fortsetzen** | Bot anhalten und wieder starten, ohne Container-Neustart |
| **Jetzt ausführen** | Sofortlauf – bricht aktuellen Schlaf-Zyklus ab |
| Countdown | Zeigt an, wann der nächste Lauf geplant ist |
| **Letzte Tipps** | Tabelle mit Ergebnissen des letzten Laufs |
| Dark/Light-Toggle | Manueller Theme-Wechsel (☀ / ☽) |

## Umgebungsvariablen

| Variable | Beschreibung | Beispiel | Pflicht |
| --- | --- | --- | --- |
| `KICKTIPP_EMAIL` | Login-E-Mail | `email@example.com` | ✅ |
| `KICKTIPP_PASSWORD` | Passwort | `geheim` | ✅ |
| `KICKTIPP_NAME_OF_COMPETITION` | Gruppenname der Tipp-Runde | `meinefussballtruppe` | ✅ |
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

Alle Werte können alternativ über die Config UI gesetzt und gespeichert werden.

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

Die Kicktipp-Loginseite verwendet Cloudflare Turnstile. Der Bot wartet vor dem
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

## Verwandte Projekte

- [antonengelhardt/kicktipp-bot](https://github.com/antonengelhardt/kicktipp-bot) – Ursprüngliches Projekt, auf dem dieser Fork basiert
- [kicktipp-bot-serverless](https://github.com/tbrodbeck/kicktipp-bot-serverless) – Playwright statt Selenium, läuft als einmaliger Job (z. B. via Cron)
