# kicktipp-bot

Der Bot setzt automatisch Tipps bei Kicktipp auf Basis der Quoten von Buchmachern. Er laeuft headless mit Selenium, loggt sich ein und traegt die Tipps regelmaessig ein.

If you are enjoying this project, consider [buying me a coffee](https://buymeacoffee.com/antonengelhardt) :)

## Run (Docker)

Install Docker and run the following commands.

```bash
# Get Image
docker pull ghcr.io/niklasbraune/kicktipp-bot:latest

# Run Container and mount your config.json
docker run \
-it \
--name kicktipp-bot \
--platform linux/amd64 \
 -v "$(pwd)/config.json:/app/config.json" \
ghcr.io/niklasbraune/kicktipp-bot:latest
```

Config UI (Web) im Container starten:

```bash
docker run \
-it \
--name kicktipp-bot-config-ui \
--platform linux/amd64 \
-p 8000:8000 \
 -v "$(pwd)/config.json:/app/config.json" \
ghcr.io/niklasbraune/kicktipp-bot:latest --config-ui
```

Das Image wird automatisch von GitHub Actions gebaut und bei jedem Push auf `main` nach [GitHub Container Registry](https://ghcr.io) gepusht (siehe `.github/workflows/docker-build.yml`).

or deploy with Kubernetes.

## Environment Variables

| Variable                       | Description                                                          | Example                                                           | Required |
| ------------------------------ | -------------------------------------------------------------------- | ----------------------------------------------------------------- | -------- |
| `KICKTIPP_EMAIL`               | Your Kicktipp email                                                  | `email@example.com`                                               | Yes      |
| `KICKTIPP_PASSWORD`            | Your Kicktipp password                                               | `password`                                                        | Yes      |
| `KICKTIPP_NAME_OF_COMPETITION` | The name of the competition you want to tip for                      | `mycoolfriendgroup`                                               | Yes      |
| `KICKTIPP_HOURS_UNTIL_GAME`    | The script will tip games which start in the next x hours            | `24`                                                              | No       |
| `KICKTIPP_RUN_EVERY_X_MINUTES` | The script will run every x minutes                                  | `60`                                                              | No       |
| `OVERWRITE_TIPS`               | If set to `true`, tips for already tipped games will be overwritten. | `false`                                                           | No       |
| `DRY_RUN`                      | If set to `true`, no tips are written or sent.                       | `false`                                                           | No       |
| `SUBMIT_BLOCKER`               | If set to `true`, tips are entered but not submitted.                | `false`                                                           | No       |
| `TIP_SCHEMA`                   | Tip calculation schema (incl. optimized).                            | `balanced`                                                        | No       |
| `PUSHOVER_USER_KEY`            | Pushover user key                                                    | `uQiRzpo4DXghDmr9QzzfQu27cmVRsG`                                  | No       |
| `PUSHOVER_API_TOKEN`           | Pushover API token                                                   | `a1b2c3d4e5f6g7h8i9j0`                                             | No       |
| `PUSHOVER_DEVICE`              | Optional Pushover device                                             | `iphone`                                                          | No       |
| `PUSHOVER_PRIORITY`            | Optional Pushover priority                                           | `0`                                                               | No       |
| `PUSHOVER_SOUND`               | Optional Pushover sound                                              | `pushover`                                                        | No       |
| `TZ`                           | The timezone for the container.                                      | `Europe/Berlin`                                                   | No       |
| `CONFIG_UI_PORT`               | Port for the config web UI.                                          | `8000`                                                            | No       |
| `ENV_FILE_PATH`                | Path to the .env file used by the UI.                                | `.env`                                                            | No       |

## Sentry

## Notifications

If you want to receive a notification when the script tips for a match, you can use the Pushover integration.

### Pushover

Set the ENV variables `PUSHOVER_USER_KEY` and `PUSHOVER_API_TOKEN`. Optional: `PUSHOVER_DEVICE`, `PUSHOVER_PRIORITY`, `PUSHOVER_SOUND`.

## Config UI

Open http://localhost:8000 to edit .env values and test the tip calculation with custom quotes.

## Related projects

- [kicktipp-bot-serverless](https://github.com/tbrodbeck/kicktipp-bot-serverless) (written by [tbrodbeck](https://github.com/tbrodbeck)) uses Playwright instead of Selenium and runs as a one time job, so that it can be scheduled by other tools like Cron
