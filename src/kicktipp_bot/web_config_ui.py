"""Web UI for configuring .env values and testing tip calculation."""

import os
import io
import zipfile
from pathlib import Path
from datetime import datetime
from typing import Dict, List
from urllib.parse import urlsplit

import requests
from flask import Flask, request, redirect, url_for, jsonify, send_file

from .models.game import Game
from .core.authentication import Authenticator, AuthenticationError, LoginRequiredError
from .core.notifications import NotificationManager
from .webdriver.webdriver_manager import WebDriverManager, BrowserBusyError
from .config import Config
from .health import health_status
from .desktop import desktop_api

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
app.register_blueprint(desktop_api)

UI_VERSION = "1.5.0"

CONFIG_FILE_PATH = os.getenv("CONFIG_FILE_PATH", "config.json")
CONFIG_UI_PORT = int(os.getenv("CONFIG_UI_PORT", "8000"))
HEALTH_PORT = int(os.getenv("HEALTH_CHECK_PORT", "8080"))

DEFAULT_ENV_KEYS: List[str] = [
    "KICKTIPP_EMAIL",
    "KICKTIPP_PASSWORD",
    "KICKTIPP_NAME_OF_COMPETITION",
    "KICKTIPP_HOURS_UNTIL_GAME",
    "KICKTIPP_RUN_EVERY_X_MINUTES",
    "OVERWRITE_TIPS",
    "DRY_RUN",
    "SUBMIT_BLOCKER",
    "TIP_SCHEMA",
    "PUSHOVER_USER_KEY",
    "PUSHOVER_API_TOKEN",
    "PUSHOVER_DEVICE",
    "PUSHOVER_PRIORITY",
    "PUSHOVER_SOUND",
    "TZ",
]

REQUIRED_KEYS = {"KICKTIPP_EMAIL", "KICKTIPP_PASSWORD", "KICKTIPP_NAME_OF_COMPETITION"}


def _required_keys() -> set[str]:
    return {"KICKTIPP_NAME_OF_COMPETITION"} if (
        Config.EXECUTION_MODE == "desktop" or Config.BROWSER_URL
    ) else REQUIRED_KEYS


@app.before_request
def protect_browser_controls():
    if request.method == "POST" and request.path in {"/test-login", "/api/browser/confirm"}:
        origin = request.headers.get("Origin")
        if (
            request.headers.get("Sec-Fetch-Site") == "cross-site"
            or (origin and urlsplit(origin).netloc != request.host)
        ):
            return jsonify({"error": "Browser-Steuerung nur von derselben Adresse erlaubt"}), 403

TIP_SCHEMA_OPTIONS = ["balanced", "conservative", "drawish", "aggressive", "optimized", "worldcup2026"]
TIP_SCHEMA_LABELS = {
    "balanced": "Balanced – ausgewogen",
    "conservative": "Conservative – defensiv",
    "drawish": "Drawish – unentschieden-lastig",
    "aggressive": "Aggressive – torreich",
    "optimized": "Optimized – datenbasiert (2. Liga)",
    "worldcup2026": "WM 2026 – Poisson-optimiert",
}
BOOL_FIELDS = {"OVERWRITE_TIPS", "DRY_RUN", "SUBMIT_BLOCKER"}
TZ_OPTIONS = [
    "Europe/Berlin",
    "Europe/Vienna",
    "Europe/Zurich",
    "Europe/Paris",
    "Europe/Amsterdam",
    "Europe/Rome",
    "Europe/Madrid",
    "Europe/London",
    "UTC",
]

FIELD_META = {
    "KICKTIPP_EMAIL": ("Kicktipp E‑Mail", "Login‑E‑Mail für Kicktipp"),
    "KICKTIPP_PASSWORD": ("Kicktipp Passwort", "Passwort für den Login"),
    "KICKTIPP_NAME_OF_COMPETITION": ("Wettbewerb", "Kurzname der Kicktipp‑Gruppe"),
    "KICKTIPP_HOURS_UNTIL_GAME": ("Stunden bis Spiel", "Tippe Spiele, die in X Stunden starten"),
    "KICKTIPP_RUN_EVERY_X_MINUTES": ("Intervall (Min)", "Bot‑Lauf alle X Minuten"),
    "OVERWRITE_TIPS": ("Tipps überschreiben", "Bereits gesetzte Tipps überschreiben"),
    "DRY_RUN": ("Dry‑Run", "Kein Absenden von Tipps oder Benachrichtigungen"),
    "SUBMIT_BLOCKER": ("Submit‑Blocker", "Tipps eintragen, aber nicht absenden"),
    "TIP_SCHEMA": ("Tip‑Schema", "Strategie der Tipp‑Berechnung"),
    "PUSHOVER_USER_KEY": ("Pushover User Key", "User‑Key für Pushover"),
    "PUSHOVER_API_TOKEN": ("Pushover API Token", "App‑Token für Pushover"),
    "PUSHOVER_DEVICE": ("Pushover Gerät", "Optionales Zielgerät"),
    "PUSHOVER_PRIORITY": ("Pushover Priorität", "Optionaler Prioritätswert"),
    "PUSHOVER_SOUND": ("Pushover Sound", "Optionaler Sound"),
    "TZ": ("Zeitzone", "z. B. Europe/Berlin"),
}

# (id, title, subtitle, keys, default_open)
SECTIONS = [
    (
        "zugangsdaten",
        "Zugangsdaten",
        "Login-Daten für deine Kicktipp-Gruppe.",
        ["KICKTIPP_EMAIL", "KICKTIPP_PASSWORD", "KICKTIPP_NAME_OF_COMPETITION"],
        True,
    ),
    (
        "zeitsteuerung",
        "Zeitsteuerung",
        "Wann und wie oft der Bot aktiv wird.",
        ["KICKTIPP_HOURS_UNTIL_GAME", "KICKTIPP_RUN_EVERY_X_MINUTES", "TZ"],
        False,
    ),
    (
        "verhalten",
        "Verhalten & Tipp‑Schema",
        "Tippstrategie und Sicherheitsschalter.",
        ["TIP_SCHEMA", "OVERWRITE_TIPS", "DRY_RUN", "SUBMIT_BLOCKER"],
        False,
    ),
    (
        "benachrichtigungen",
        "Benachrichtigungen",
        "Push-Nachrichten via Pushover, sobald der Bot tippt.",
        ["PUSHOVER_USER_KEY", "PUSHOVER_API_TOKEN", "PUSHOVER_DEVICE", "PUSHOVER_PRIORITY", "PUSHOVER_SOUND"],
        False,
    ),
]


def _default_config_values() -> Dict[str, str]:
    return {key: "" for key in DEFAULT_ENV_KEYS}


def _ensure_config_file(file_path: str) -> None:
    if not os.path.exists(file_path):
        _write_config_file(file_path, _default_config_values())
        return

    current = _load_config_file(file_path)
    updates: Dict[str, str] = {}
    for key in DEFAULT_ENV_KEYS:
        if key not in current:
            updates[key] = ""

    if not current or updates:
        merged = _default_config_values()
        merged.update(current)
        merged.update(updates)
        _write_config_file(file_path, merged)


def _load_config_file(file_path: str) -> Dict[str, str]:
    if not os.path.exists(file_path):
        return {}
    try:
        import json
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return {k: str(v) for k, v in data.items() if v is not None}
    except Exception:
        return {}
    return {}


def _write_config_file(file_path: str, updates: Dict[str, str]) -> None:
    import json
    current = _load_config_file(file_path)
    current.update(updates)
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(current, f, indent=2, ensure_ascii=False)


def _get_all_keys(file_values: Dict[str, str]) -> List[str]:
    return list(DEFAULT_ENV_KEYS)


def _get_current_values(all_keys: List[str]) -> Dict[str, str]:
    file_values = _load_config_file(CONFIG_FILE_PATH)
    values: Dict[str, str] = {}
    for key in all_keys:
        values[key] = file_values.get(key, os.getenv(key, ""))
    if values.get("TIP_SCHEMA", "") == "":
        values["TIP_SCHEMA"] = "balanced"
    return values


def _input_type(key: str) -> str:
    if "PASSWORD" in key or "TOKEN" in key:
        return "password"
    return "text"


def _render_control(key: str, values: Dict[str, str], missing_required: set) -> str:
    if key == "TIP_SCHEMA":
        options = "".join(
            f'<option value="{o}" {"selected" if o == values.get(key, "") else ""}>'
            f'{TIP_SCHEMA_LABELS.get(o, o)}</option>'
            for o in TIP_SCHEMA_OPTIONS
        )
        return f'<select name="{key}">{options}</select>'

    if key in BOOL_FIELDS:
        current = str(values.get(key, "false")).lower()
        on_id, off_id = f"{key}_on", f"{key}_off"
        return (
            '<div class="switch-group">'
            f'<input class="switch-input" type="radio" id="{on_id}" name="{key}" value="true" '
            f'{"checked" if current == "true" else ""}/>'
            f'<label class="switch-label switch-on" for="{on_id}">An</label>'
            f'<input class="switch-input" type="radio" id="{off_id}" name="{key}" value="false" '
            f'{"checked" if current != "true" else ""}/>'
            f'<label class="switch-label switch-off" for="{off_id}">Aus</label>'
            '</div>'
        )

    if key == "TZ":
        options = "".join(
            f'<option value="{tz}" {"selected" if tz == values.get(key, "") else ""}>{tz}</option>'
            for tz in TZ_OPTIONS
        )
        return f'<select name="{key}">{options}</select>'

    class_attr = "required-missing" if key in missing_required else ""
    return (
        f'<input class="{class_attr}" type="{_input_type(key)}" name="{key}" '
        f'value="{values.get(key, "")}" />'
    )


def _render_field(key: str, values: Dict[str, str], missing_required: set) -> str:
    label, description = FIELD_META.get(key, (key, ""))
    req_marker = ' <span class="req">*</span>' if key in _required_keys() else ""
    control = _render_control(key, values, missing_required)
    return (
        f'<div class="field"><label>{label}{req_marker}</label>'
        f'<div class="notice">{description}</div>{control}</div>'
    )


def _render_section(
    section_id: str,
    title: str,
    subtitle: str,
    keys: List[str],
    values: Dict[str, str],
    missing_required: set,
    default_open: bool = True,
) -> str:
    if section_id == "zugangsdaten" and Config.EXECUTION_MODE == "desktop":
        keys = [key for key in keys if key not in {"KICKTIPP_EMAIL", "KICKTIPP_PASSWORD"}]
        subtitle = "Tippgruppe für deine vorhandene Desktop-Browser-Anmeldung."
    fields_html = "".join(_render_field(k, values, missing_required) for k in keys)

    extra = ""
    if section_id == "zugangsdaten":
        login_label = "Login öffnen / prüfen" if Config.BROWSER_URL else "Login testen"
        browser_controls = (
            '<button class="btn btn-outline" type="button" id="browser-open-btn">Browser öffnen</button>'
            '<button class="btn btn-outline" type="button" id="login-confirm-btn">Anmeldung bestätigen</button>'
        ) if Config.BROWSER_URL else ""
        extra = (
            '<div class="actions">'
            f'<button class="btn btn-outline" type="button" id="login-test-btn">{login_label}</button>'
            f'{browser_controls}'
            '</div>'
            '<div id="login-test-result" class="alert" style="display:none;margin-top:10px;"></div>'
        )
        if Config.BROWSER_URL:
            extra += (
                '<p class="notice">Im Browser direkt bei Kicktipp anmelden, dann hier die Anmeldung '
                'bestätigen. E-Mail und Passwort müssen nicht im Bot gespeichert werden. '
                'Browser-Zugang über Port 7900 nur im LAN/VPN oder per SSH-Tunnel verwenden.</p>'
            )
        if Config.EXECUTION_MODE == "desktop":
            extra = (
                '<div class="actions"><a class="btn btn-outline" href="/desktop-extension.zip">'
                'Desktop-Erweiterung herunterladen</a></div>'
                '<p class="notice">Chrome/Brave: ZIP entpacken, unter chrome://extensions den '
                'Entwicklermodus aktivieren und den entpackten Ordner laden. Im Erweiterungs-Popup '
                'diese Bot-Adresse und deinen Desktop-Token aus Dockge eintragen. Die bestehende '
                'Kicktipp-Anmeldung wird in einem eigenen Tab verwendet. Bei Fehlern dort manuell '
                'prüfen und im Popup fortsetzen. Rechner und Browser müssen eingeschaltet bleiben.</p>'
            )

    collapsed_class = "" if default_open else " collapsed"
    body_style = "" if default_open else ' style="display:none"'

    return f"""
    <section id="{section_id}" class="card{collapsed_class}">
        <div class="card-header collapsible">
            <div>
                <strong>{title}</strong>
                <div class="notice">{subtitle}</div>
            </div>
            <span class="chevron">&#8250;</span>
        </div>
        <div class="card-body"{body_style}>
            <div class="form-grid">{fields_html}</div>
            {extra}
        </div>
    </section>
    """


STYLE = """
<style>
    /* ── Theme variables ──────────────────────────────────── */
    :root {
        color-scheme: light dark;
        --bg: #0b1020;
        --card: #141b2d;
        --text: #e8edf6;
        --muted: #9aa7bd;
        --accent: #6ea8fe;
        --accent-2: #36d399;
        --danger: #ff7b7b;
        --warn: #ffd166;
        --border: rgba(255,255,255,0.08);
        --shadow: 0 4px 20px rgba(0,0,0,0.2);
        --brand-red: #c0392b;
        --brand-red-dark: #962e22;
        --tip-badge-bg: #6ea8fe;
        --tip-badge-text: #0b1020;
    }
    @media (prefers-color-scheme: light) {
        html:not([data-theme="dark"]) {
            --bg: #f0f2f7;
            --card: #ffffff;
            --text: #0c1324;
            --muted: #5b6780;
            --accent: #2563eb;
            --accent-2: #059669;
            --danger: #dc2626;
            --warn: #d97706;
            --border: rgba(10,20,40,0.09);
            --shadow: 0 4px 20px rgba(10,20,40,0.08);
            --tip-badge-bg: #2563eb;
            --tip-badge-text: #fff;
        }
    }
    html[data-theme="light"] {
        --bg: #f0f2f7;
        --card: #ffffff;
        --text: #0c1324;
        --muted: #5b6780;
        --accent: #2563eb;
        --accent-2: #059669;
        --danger: #dc2626;
        --warn: #d97706;
        --border: rgba(10,20,40,0.09);
        --shadow: 0 4px 20px rgba(10,20,40,0.08);
        --tip-badge-bg: #2563eb;
        --tip-badge-text: #fff;
    }
    * { box-sizing: border-box; }
    body {
        margin: 0;
        font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif;
        background: var(--bg);
        color: var(--text);
        transition: background 0.2s, color 0.2s;
    }

    /* ── Topbar ─────────────────────────────────────────── */
    .topbar {
        background: linear-gradient(135deg, var(--brand-red), var(--brand-red-dark));
        color: #fff;
        padding: 13px 24px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        box-shadow: 0 2px 12px rgba(0,0,0,0.3);
    }
    .brand { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
    .brand span { font-weight: 400; opacity: 0.8; }
    .theme-btn {
        background: rgba(255,255,255,0.15);
        border: 1px solid rgba(255,255,255,0.25);
        color: #fff;
        width: 34px; height: 34px;
        border-radius: 9px;
        cursor: pointer;
        font-size: 17px;
        display: flex; align-items: center; justify-content: center;
        transition: background 0.15s;
        line-height: 1;
    }
    .theme-btn:hover { background: rgba(255,255,255,0.28); }

    /* ── Subheader ──────────────────────────────────────── */
    .subheader {
        background: var(--card);
        border-bottom: 1px solid var(--border);
        padding: 10px 24px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 10px;
        flex-wrap: wrap;
    }
    .subheader-left { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .subheader .page-title { font-weight: 700; font-size: 15px; margin-right: 4px; }
    .subheader .meta { color: var(--muted); font-size: 12px; display: flex; gap: 12px; flex-wrap: wrap; align-items: center; }

    /* ── Status pill ────────────────────────────────────── */
    .status-pill {
        display: inline-flex; align-items: center; gap: 7px;
        padding: 4px 11px; border-radius: 999px;
        font-size: 12px; font-weight: 700;
        border: 1px solid transparent;
        background: rgba(127,127,127,0.1);
        color: var(--muted);
    }
    .status-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--muted); flex-shrink: 0; }
    .status-pill.status-success { background: rgba(54,211,153,0.14); border-color: rgba(54,211,153,0.28); color: #25a878; }
    .status-pill.status-success .status-dot { background: #25a878; }
    .status-pill.status-warn { background: rgba(255,209,102,0.14); border-color: rgba(255,209,102,0.28); color: #b97a06; }
    .status-pill.status-warn .status-dot { background: #b97a06; }
    .status-pill.status-danger { background: rgba(220,38,38,0.1); border-color: rgba(220,38,38,0.22); color: var(--danger); }
    .status-pill.status-danger .status-dot { background: var(--danger); }
    .status-pill.status-paused { background: rgba(110,168,254,0.12); border-color: rgba(110,168,254,0.25); color: var(--accent); }
    .status-pill.status-paused .status-dot { background: var(--accent); }

    /* ── Control buttons ────────────────────────────────── */
    .btn-stop  { background: rgba(220,38,38,0.09);  color: var(--danger); border: 1px solid rgba(220,38,38,0.25); }
    .btn-start { background: rgba(54,211,153,0.09); color: #25a878;       border: 1px solid rgba(54,211,153,0.25); }
    .btn-run   { background: rgba(110,168,254,0.1); color: var(--accent);  border: 1px solid rgba(110,168,254,0.25); }
    .btn-stop:hover  { background: rgba(220,38,38,0.18); }
    .btn-start:hover { background: rgba(54,211,153,0.18); }
    .btn-run:hover   { background: rgba(110,168,254,0.2); }

    /* ── Layout ─────────────────────────────────────────── */
    .layout {
        max-width: 860px;
        margin: 0 auto;
        padding: 28px 24px;
        display: flex;
        flex-direction: column;
        gap: 16px;
    }
    @media (max-width: 600px) { .layout { padding: 16px; } }

    /* ── Cards ──────────────────────────────────────────── */
    .card {
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 16px;
        box-shadow: var(--shadow);
        overflow: hidden;
    }
    .card-header { padding: 16px 20px; border-bottom: 1px solid var(--border); }
    .card-header.collapsible {
        cursor: pointer; user-select: none;
        display: flex; align-items: center; justify-content: space-between; gap: 12px;
    }
    .card-header.collapsible:hover { background: rgba(127,127,127,0.04); }
    .chevron { font-size: 20px; color: var(--muted); transition: transform 0.22s ease; flex-shrink: 0; line-height: 1; }
    .card.collapsed .chevron { transform: rotate(-90deg); }
    .card-body { padding: 20px; }

    /* ── Alerts ─────────────────────────────────────────── */
    .alert { padding: 12px 14px; border-radius: 12px; margin-bottom: 14px; border: 1px solid transparent; }
    .alert-danger  { background: rgba(255,123,123,0.12); border-color: rgba(255,123,123,0.35); color: var(--danger); }
    .alert-warn    { background: rgba(255,209,102,0.12); border-color: rgba(255,209,102,0.35); color: var(--warn); }
    .alert-success { background: rgba(54,211,153,0.12);  border-color: rgba(54,211,153,0.35);  color: #25a878; }

    /* ── Form fields ────────────────────────────────────── */
    .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px 18px; }
    @media (max-width: 600px) { .form-grid { grid-template-columns: 1fr; } }
    .field { display: flex; flex-direction: column; gap: 6px; }
    .field label { font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
    .field label .req { color: var(--danger); }
    .field input, .field select {
        width: 100%; padding: 10px 12px; border-radius: 10px;
        border: 1px solid var(--border);
        background: var(--bg); color: var(--text); outline: none; font-size: 14px;
    }
    .field select option { color: var(--text); background: var(--card); }
    .field input:focus, .field select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(110,168,254,0.2); }
    .field input.required-missing { border-color: rgba(220,38,38,0.6); box-shadow: 0 0 0 2px rgba(220,38,38,0.15); }

    /* ── Segmented switch ───────────────────────────────── */
    .switch-group { display: inline-flex; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; width: fit-content; }
    .switch-input { display: none; }
    .switch-label { padding: 9px 18px; font-size: 13px; font-weight: 600; cursor: pointer; color: var(--muted); transition: background .15s, color .15s; }
    .switch-label.switch-on { border-right: 1px solid var(--border); }
    .switch-input:checked + .switch-label.switch-on  { background: var(--accent-2); color: #06281c; }
    .switch-input:checked + .switch-label.switch-off { background: rgba(127,127,127,0.2); color: var(--text); }

    /* ── Generic buttons ────────────────────────────────── */
    .actions { display: flex; align-items: center; gap: 12px; margin-top: 16px; flex-wrap: wrap; }
    .btn {
        padding: 10px 18px; border-radius: 12px; border: 1px solid transparent;
        font-weight: 600; font-size: 14px; cursor: pointer;
        background: linear-gradient(135deg, var(--accent), #8ab4ff);
        color: #0b1020; transition: opacity .15s;
    }
    .btn:hover { opacity: 0.88; }
    .btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .btn-outline { background: transparent; color: var(--text); border-color: var(--border); }
    .btn-sm { padding: 5px 13px; font-size: 13px; border-radius: 9px; }
    .notice { color: var(--muted); font-size: 12px; }

    /* ── Tips table ─────────────────────────────────────── */
    .tips-table { width: 100%; border-collapse: collapse; font-size: 14px; }
    .tips-table th {
        text-align: left; color: var(--muted);
        font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em;
        padding: 8px 14px; border-bottom: 1px solid var(--border); font-weight: 600;
    }
    .tips-table td { padding: 11px 14px; border-bottom: 1px solid var(--border); }
    .tips-table tr:last-child td { border-bottom: none; }
    .tips-table tr:hover td { background: rgba(127,127,127,0.04); }
    .tip-badge {
        display: inline-block;
        background: var(--tip-badge-bg); color: var(--tip-badge-text);
        padding: 2px 11px; border-radius: 7px; font-weight: 800; font-size: 14px; letter-spacing: 0.04em;
    }
    .schema-tag {
        display: inline-block; background: rgba(127,127,127,0.12);
        color: var(--muted); padding: 2px 8px; border-radius: 6px; font-size: 12px;
    }

    /* ── Test form ──────────────────────────────────────── */
    .checkbox { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .checkbox label { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text); }
</style>
"""

SCRIPT = """
<script>
(function () {

    /* ── Dark/Light theme toggle ────────────────────────── */
    var themeBtn = document.getElementById('theme-toggle');
    var html = document.documentElement;

    function isDarkMode() {
        var t = html.getAttribute('data-theme');
        if (t === 'dark') return true;
        if (t === 'light') return false;
        return window.matchMedia('(prefers-color-scheme: dark)').matches;
    }

    function applyThemeIcon() {
        if (!themeBtn) return;
        themeBtn.textContent = isDarkMode() ? '☀' : '☽';
        themeBtn.title = isDarkMode() ? 'Zum hellen Modus wechseln' : 'Zum dunklen Modus wechseln';
    }

    var savedTheme = localStorage.getItem('kb-theme');
    if (savedTheme) html.setAttribute('data-theme', savedTheme);
    applyThemeIcon();

    if (themeBtn) {
        themeBtn.addEventListener('click', function() {
            var newTheme = isDarkMode() ? 'light' : 'dark';
            html.setAttribute('data-theme', newTheme);
            localStorage.setItem('kb-theme', newTheme);
            applyThemeIcon();
        });
    }

    /* ── Collapsible sections ───────────────────────────── */
    document.querySelectorAll('.card-header.collapsible').forEach(function(header) {
        header.addEventListener('click', function() {
            var card = header.closest('.card');
            var body = card.querySelector('.card-body');
            var collapsed = card.classList.toggle('collapsed');
            body.style.display = collapsed ? 'none' : '';
        });
    });

    /* ── Status-Polling (same-origin proxy) ─────────────── */
    var statusPill  = document.getElementById('bot-status-pill');
    var statusText  = document.getElementById('bot-status-text');
    var lastRunEl   = document.getElementById('last-run-text');
    var countdownEl = document.getElementById('countdown-text');
    var toggleBtn   = document.getElementById('bot-toggle-btn');
    var runNowBtn   = document.getElementById('run-now-btn');

    var _nextRunAt = null;

    function setStatus(label, cssClass) {
        if (!statusPill) return;
        statusPill.className = 'status-pill ' + cssClass;
        if (statusText) statusText.textContent = label;
    }

    function updateToggleBtn(paused) {
        if (!toggleBtn) return;
        if (paused) {
            toggleBtn.textContent = 'Fortsetzen';
            toggleBtn.className = 'btn btn-sm btn-start';
            toggleBtn.dataset.action = 'resume';
        } else {
            toggleBtn.textContent = 'Pausieren';
            toggleBtn.className = 'btn btn-sm btn-stop';
            toggleBtn.dataset.action = 'pause';
        }
    }

    async function refreshStatus() {
        try {
            var res = await fetch('/api/status');
            if (!res.ok) throw new Error('not ok');
            var data = await res.json();
            var status = String(data.status || '').toLowerCase();
            var paused = data.paused === true;
            var loginRequired = data.login_required === true;
            var desktopAttention = data.desktop_attention === true;
            var desktopMode = data.execution_mode === 'desktop';
            var loginAlert = document.getElementById('manual-login-alert');
            if (loginAlert) {
                loginAlert.style.display = (loginRequired || desktopAttention) ? 'block' : 'none';
                loginAlert.textContent = data.last_error || '';
            }

            if (desktopAttention) {
                setStatus('Desktop: Aktion erforderlich', 'status-warn');
            } else if (loginRequired) {
                setStatus('Anmeldung erforderlich', 'status-warn');
            } else if (paused || status === 'paused') {
                setStatus('Pausiert', 'status-paused');
            } else if (desktopMode && !data.desktop_connected) {
                setStatus('Desktop offline', 'status-warn');
            } else if (status === 'desktop_waiting') {
                setStatus('Wartet auf Desktop', 'status-warn');
            } else if (['healthy', 'ready', 'sleeping'].includes(status)) {
                setStatus('Läuft', 'status-success');
            } else if (status === 'waiting') {
                setStatus('Wartet', 'status-warn');
            } else if (status === 'error') {
                setStatus('Fehler', 'status-danger');
            } else if (status === 'starting') {
                setStatus('Startet', 'status-warn');
            } else if (status === 'unreachable') {
                setStatus('Gestoppt', 'status-danger');
            } else {
                setStatus('Unbekannt', '');
            }

            updateToggleBtn(paused || status === 'paused');

            _nextRunAt = data.next_run_at ? new Date(data.next_run_at) : null;

            if (lastRunEl) {
                lastRunEl.textContent = data.last_successful_run
                    ? 'Letzter Lauf: ' + new Date(data.last_successful_run).toLocaleString('de-DE', {day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})
                    : '';
            }

            updateTipsTable(data.last_tips || []);
            if (desktopMode && data.last_tips_draft) {
                var count = document.getElementById('tips-count');
                if (count) count.textContent += ' — nur Entwurf, nicht abgesendet';
            }
        } catch (err) {
            setStatus('Gestoppt', 'status-danger');
        }
    }

    /* ── Countdown timer (ticks every second) ───────────── */
    function tickCountdown() {
        if (!countdownEl) return;
        if (!_nextRunAt) { countdownEl.textContent = ''; return; }
        var remaining = Math.floor((_nextRunAt - Date.now()) / 1000);
        if (remaining <= 0) { countdownEl.textContent = 'Läuft gleich…'; return; }
        var h = Math.floor(remaining / 3600);
        var m = Math.floor((remaining % 3600) / 60);
        var s = remaining % 60;
        var str = 'Nächster Lauf in ';
        if (h > 0) str += h + 'h ' + m + 'min';
        else if (m > 0) str += m + 'min ' + s + 's';
        else str += s + 's';
        countdownEl.textContent = str;
    }
    setInterval(tickCountdown, 1000);

    /* ── Pause/Resume ───────────────────────────────────── */
    if (toggleBtn) {
        toggleBtn.addEventListener('click', async function() {
            var action = toggleBtn.dataset.action || 'pause';
            toggleBtn.disabled = true;
            try {
                await fetch('/api/' + action, { method: 'POST' });
                await refreshStatus();
            } finally {
                toggleBtn.disabled = false;
            }
        });
    }

    /* ── Run Now ────────────────────────────────────────── */
    if (runNowBtn) {
        runNowBtn.addEventListener('click', async function() {
            runNowBtn.disabled = true;
            runNowBtn.textContent = '⏳ Gestartet…';
            _nextRunAt = null;
            if (countdownEl) countdownEl.textContent = '';
            try {
                var response = await fetch('/api/run', { method: 'POST' });
                if (!response.ok) {
                    var data = await response.json();
                    throw new Error(data.error || 'Lauf konnte nicht gestartet werden.');
                }
                await refreshStatus();
            } catch (error) {
                window.alert(error.message);
            } finally {
                setTimeout(function() {
                    runNowBtn.disabled = false;
                    runNowBtn.textContent = 'Jetzt ausführen';
                }, 4000);
            }
        });
    }

    /* ── Tips table ─────────────────────────────────────── */
    var tipsCard  = document.getElementById('tips-card');
    var tipsTbody = document.getElementById('tips-tbody');
    var tipsCount = document.getElementById('tips-count');

    function escapeHtml(value) {
        return String(value || '').replace(/[&<>"']/g, function(character) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[character];
        });
    }

    function updateTipsTable(tips) {
        if (!tipsCard || !tipsTbody) return;
        if (!tips || tips.length === 0) {
            tipsCard.style.display = 'none';
            return;
        }
        tipsCard.style.display = '';
        if (tipsCount) tipsCount.textContent = tips.length + ' Tipp' + (tips.length !== 1 ? 's' : '');

        tipsTbody.innerHTML = tips.map(function(t) {
            var dt = t.game_time ? new Date(t.game_time).toLocaleString('de-DE', {day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}) : '';
            var q = Array.isArray(t.quotes) ? t.quotes.join(' / ') : (t.quotes || '');
            return '<tr>' +
                '<td>' + escapeHtml(t.home_team) + ' <span style="opacity:.45">vs</span> ' + escapeHtml(t.away_team) + '</td>' +
                '<td><span class="tip-badge">' + (t.tip || '') + '</span></td>' +
                '<td><span class="schema-tag">' + (t.schema || '') + '</span></td>' +
                '<td style="color:var(--muted);font-size:13px">' + q + '</td>' +
                '<td style="color:var(--muted);font-size:13px;white-space:nowrap">' + dt + '</td>' +
                '</tr>';
        }).join('');
    }

    /* ── Login-Test ─────────────────────────────────────── */
    var loginBtn = document.getElementById('login-test-btn');
    var loginResult = document.getElementById('login-test-result');
    var browserBtn = document.getElementById('browser-open-btn');
    var confirmBtn = document.getElementById('login-confirm-btn');
    if (browserBtn) {
        browserBtn.addEventListener('click', function() {
            var url = new URL(window.location.href);
            url.port = '7900';
            url.pathname = '/';
            url.search = '?autoconnect=1&resize=scale';
            url.hash = '';
            window.open(url.href, '_blank', 'noopener,noreferrer');
        });
    }
    if (confirmBtn) {
        confirmBtn.addEventListener('click', async function() {
            confirmBtn.disabled = true;
            loginResult.style.display = 'block';
            try {
                var res = await fetch('/api/browser/confirm', { method: 'POST' });
                var data = await res.json();
                loginResult.className = res.ok ? 'alert alert-success' : 'alert alert-warn';
                loginResult.textContent = data.error || data.message;
                await refreshStatus();
            } catch (err) {
                loginResult.className = 'alert alert-danger';
                loginResult.textContent = 'Fehler: ' + err;
            } finally {
                confirmBtn.disabled = false;
            }
        });
    }
    if (loginBtn) {
        loginBtn.addEventListener('click', async function() {
            loginBtn.disabled = true;
            loginResult.style.display = 'block';
            loginResult.className = 'alert alert-warn';
            loginResult.textContent = 'Login wird getestet… (kann einige Sekunden dauern)';
            try {
                var res = await fetch('/test-login', { method: 'POST' });
                var data = await res.json();
                loginResult.className = res.status === 409 ? 'alert alert-warn' :
                    ((!res.ok || data.error) ? 'alert alert-danger' : 'alert alert-success');
                loginResult.textContent = data.error || data.message || 'OK';
                await refreshStatus();
            } catch (err) {
                loginResult.className = 'alert alert-danger';
                loginResult.textContent = 'Fehler: ' + err;
            } finally {
                loginBtn.disabled = false;
            }
        });
    }

    /* ── Pushover-Test ──────────────────────────────────── */
    var pushBtn = document.getElementById('pushover-test-btn');
    var pushResult = document.getElementById('pushover-test-result');
    var pushMessage = document.getElementById('pushover-test-message');
    if (pushBtn) {
        pushBtn.addEventListener('click', async function() {
            pushResult.style.display = 'block';
            pushResult.className = 'alert alert-warn';
            pushResult.textContent = 'Wird gesendet…';
            try {
                var res = await fetch('/test-pushover', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ message: pushMessage ? pushMessage.value : '' })
                });
                var data = await res.json();
                pushResult.className = (!res.ok || data.error) ? 'alert alert-danger' : 'alert alert-success';
                pushResult.textContent = data.error || data.message || 'OK';
            } catch (err) {
                pushResult.className = 'alert alert-danger';
                pushResult.textContent = 'Fehler: ' + err;
            }
        });
    }

    /* ── Quoten-Test form ───────────────────────────────── */
    var testForm = document.getElementById('test-form');
    var testResult = document.getElementById('test-result');
    if (testForm) {
        testForm.addEventListener('submit', async function(e) {
            e.preventDefault();
            testResult.style.display = 'none';
            testResult.className = 'alert';
            try {
                var res = await fetch('/test', { method: 'POST', body: new FormData(testForm) });
                var data = await res.json();
                if (!res.ok || data.error) {
                    testResult.className = 'alert alert-danger';
                    testResult.textContent = data.error || 'Unbekannter Fehler';
                } else {
                    var tip = data.tip ? data.tip[0] + ':' + data.tip[1] : '-';
                    testResult.className = 'alert alert-warn';
                    testResult.innerHTML = '<strong>Ergebnis</strong><br/>' +
                        data.home_team + ' vs ' + data.away_team + '<br/>' +
                        'Tipp: <strong>' + tip + '</strong> &nbsp; Schema: ' + data.schema + '<br/>' +
                        'Quoten: ' + (Array.isArray(data.quotes) ? data.quotes.join(' / ') : data.quotes);
                }
                testResult.style.display = 'block';
            } catch (err) {
                testResult.className = 'alert alert-danger';
                testResult.textContent = 'Fehler: ' + err;
                testResult.style.display = 'block';
            }
        });
    }

    refreshStatus();
    setInterval(refreshStatus, 10000);

})();
</script>
"""


@app.get("/")
def index():
    _ensure_config_file(CONFIG_FILE_PATH)
    file_values = _load_config_file(CONFIG_FILE_PATH)
    all_keys = _get_all_keys(file_values)
    values = _get_current_values(all_keys)
    error_message = request.args.get("error")
    saved_message = request.args.get("saved")
    exported_message = request.args.get("exported")

    missing_required = {k for k in _required_keys() if not str(values.get(k, "")).strip()}

    error_block = ""
    if error_message:
        error_block = f"<div class='alert alert-danger'><strong>Fehler:</strong> {error_message}</div>"

    saved_block = ""
    if saved_message:
        saved_block = "<div class='alert alert-success'><strong>Gespeichert</strong> – Konfiguration wurde übernommen.</div>"

    exported_block = ""
    if exported_message:
        exported_block = "<div class='alert alert-success'><strong>.env erstellt</strong> – Datei wurde erzeugt.</div>"

    dry_run_block = ""
    if str(values.get("DRY_RUN", "")).lower() == "true":
        dry_run_block = "<div class='alert alert-warn'><strong>Dry-Run aktiv:</strong> Tipps werden nicht abgesendet.</div>"

    sections_html = "".join(
        _render_section(sid, title, subtitle, keys, values, missing_required, default_open)
        for sid, title, subtitle, keys, default_open in SECTIONS
    )

    schema_test_options = "".join(f'<option value="{o}">{o}</option>' for o in TIP_SCHEMA_OPTIONS)

    body = f"""
        <div class="topbar">
            <div class="brand">kicktipp<span>-bot</span></div>
            <button id="theme-toggle" class="theme-btn" title="Theme wechseln">&#9728;</button>
        </div>
        <div class="subheader">
            <div class="subheader-left">
                <div class="page-title">Konfiguration</div>
                <div class="status-pill" id="bot-status-pill">
                    <span class="status-dot"></span>
                    <span id="bot-status-text">...</span>
                </div>
                <button id="bot-toggle-btn" class="btn btn-sm btn-stop" data-action="pause">Pausieren</button>
                <button id="run-now-btn" class="btn btn-sm btn-run">Jetzt ausführen</button>
            </div>
            <div class="meta">
                <span>v{UI_VERSION}</span>
                <span id="last-run-text"></span>
                <span id="countdown-text"></span>
            </div>
        </div>
        <div class="layout">
            {error_block}
            {saved_block}
            {exported_block}
            {dry_run_block}
            <div id="manual-login-alert" class="alert alert-warn" style="display:none"></div>

            <section id="tips-card" class="card" style="display:none">
                <div class="card-header collapsible">
                    <div>
                        <strong>Letzte Tipps</strong>
                        <div class="notice" id="tips-count"></div>
                    </div>
                    <span class="chevron">&#8250;</span>
                </div>
                <div class="card-body" style="padding:0">
                    <table class="tips-table">
                        <thead>
                            <tr>
                                <th>Spiel</th>
                                <th>Tipp</th>
                                <th>Schema</th>
                                <th>Quoten</th>
                                <th>Anstoß</th>
                            </tr>
                        </thead>
                        <tbody id="tips-tbody"></tbody>
                    </table>
                </div>
            </section>

            <form method="post" action="/save" style="display:flex;flex-direction:column;gap:16px;">
                {sections_html}
                <div class="actions" style="margin-top:8px;">
                    <button class="btn" type="submit">Speichern</button>
                    <button class="btn btn-outline" type="reset">Zurücksetzen</button>
                </div>
                <div class="notice" style="margin-top:8px;">Änderungen werden beim nächsten Bot-Zyklus automatisch übernommen.</div>
            </form>

            <section class="card collapsed">
                <div class="card-header collapsible">
                    <div>
                        <strong>Quoten-Test</strong>
                        <div class="notice">Dry-Run der Tipp-Berechnung ohne Selenium.</div>
                    </div>
                    <span class="chevron">&#8250;</span>
                </div>
                <div class="card-body" style="display:none">
                    <form class="form-grid" method="post" action="/test" id="test-form">
                        <div class="field">
                            <label>Heimteam</label>
                            <input name="home_team" value="Team A" />
                        </div>
                        <div class="field">
                            <label>Auswärtsteam</label>
                            <input name="away_team" value="Team B" />
                        </div>
                        <div class="field" style="grid-column:1/-1">
                            <label>Quoten (Format: 1.50,3.20,5.00)</label>
                            <input name="quotes" value="1.50,3.20,5.00" />
                        </div>
                        <div class="field">
                            <label>Schema</label>
                            <select name="schema">{schema_test_options}</select>
                        </div>
                        <div class="field">
                            <label>Submit‑Blocker</label>
                            <div class="checkbox">
                                <input type="checkbox" name="submit_blocker" value="true" />
                                <span class="notice">Nur Test-Ausgabe</span>
                            </div>
                        </div>
                        <div class="actions" style="grid-column:1/-1;margin-top:4px">
                            <button class="btn" type="submit">Test ausführen</button>
                        </div>
                    </form>
                    <div id="test-result" class="alert" style="display:none;margin-top:14px;"></div>
                </div>
            </section>

            <section class="card collapsed">
                <div class="card-header collapsible">
                    <div>
                        <strong>Pushover-Test</strong>
                        <div class="notice">Sendet eine Testbenachrichtigung mit den aktuellen Pushover-Daten.</div>
                    </div>
                    <span class="chevron">&#8250;</span>
                </div>
                <div class="card-body" style="display:none">
                    <div class="form-grid">
                        <div class="field" style="grid-column:1/-1">
                            <label>Nachricht</label>
                            <input id="pushover-test-message" value="Testnachricht vom Kicktipp Bot" />
                        </div>
                    </div>
                    <div class="actions">
                        <button class="btn" type="button" id="pushover-test-btn">Pushover testen</button>
                    </div>
                    <div id="pushover-test-result" class="alert" style="display:none;margin-top:14px;"></div>
                </div>
            </section>
        </div>
    """

    html = f"""<!doctype html>
        <html lang="de">
        <head>
            <meta charset="utf-8"/>
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>Kicktipp Bot</title>
            <link rel="icon" type="image/svg+xml" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='7' fill='%23c0392b'/><text x='16' y='23' text-anchor='middle' fill='white' font-family='system-ui,sans-serif' font-weight='800' font-size='15'>kb</text></svg>">
            {STYLE}
        </head>
        <body>
            {body}
            {SCRIPT}
        </body>
        </html>
        """
    return html


@app.post("/save")
def save():
    updates: Dict[str, str] = {}
    file_values = _load_config_file(CONFIG_FILE_PATH)
    all_keys = _get_all_keys(file_values)
    for key in all_keys:
        if key in request.form:
            updates[key] = request.form.get(key, "").strip()

    tip_schema = updates.get("TIP_SCHEMA")
    if tip_schema and tip_schema.lower() not in TIP_SCHEMA_OPTIONS:
        return redirect(url_for("index", error="Ungültiges TIP_SCHEMA"))

    _write_config_file(CONFIG_FILE_PATH, updates)
    return redirect(url_for("index", saved="1"))


@app.post("/export-env")
def export_env():
    file_values = _load_config_file(CONFIG_FILE_PATH)
    all_keys = _get_all_keys(file_values)
    updates: Dict[str, str] = {}
    for key in all_keys:
        if key in request.form:
            updates[key] = request.form.get(key, "").strip()
    if updates:
        _write_config_file(CONFIG_FILE_PATH, updates)

    file_values = _load_config_file(CONFIG_FILE_PATH)
    env_lines = [f"{key}={file_values.get(key, '')}" for key in all_keys]
    with open(".env", "w", encoding="utf-8") as f:
        f.write("\n".join(env_lines) + "\n")

    return redirect(url_for("index", exported="1"))


@app.post("/test")
def test():
    home_team = request.form.get("home_team", "Team A").strip() or "Team A"
    away_team = request.form.get("away_team", "Team B").strip() or "Team B"
    quotes_raw = request.form.get("quotes", "1.50,3.20,5.00")
    schema = request.form.get("schema", "balanced").strip().lower()
    submit_blocker = request.form.get("submit_blocker") == "true"

    try:
        quotes = [q.strip() for q in quotes_raw.split(",")]
        game = Game(home_team, away_team, quotes, datetime.now())
        tip = game.calculate_tip(schema=schema)
        return jsonify({
            "home_team": home_team,
            "away_team": away_team,
            "quotes": quotes,
            "schema": schema,
            "tip": [tip[0], tip[1]],
            "submit_blocker": submit_blocker
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.post("/test-login")
def test_login():
    if Config.EXECUTION_MODE == "desktop":
        return jsonify({"error": "Bitte im normalen Browser anmelden und das Erweiterungs-Popup verwenden"}), 409
    try:
        Config.reload_from_env()
        if not Config.validate_required_config():
            return jsonify({
                "error": "Fehlender Pflichtwert: KICKTIPP_NAME_OF_COMPETITION" if Config.BROWSER_URL else
                    "Fehlende Pflichtwerte: KICKTIPP_EMAIL, KICKTIPP_PASSWORD, KICKTIPP_NAME_OF_COMPETITION"
            }), 400

        with WebDriverManager.browser_session(blocking=False, headless_override=True) as driver:
            authenticator = Authenticator(driver)
            authenticator.login()
            if health_status.login_required:
                health_status.clear_login_required()
                health_status.request_run()
            return jsonify({"message": "Login erfolgreich"})

    except BrowserBusyError as e:
        return jsonify({"error": str(e)}), 409
    except LoginRequiredError as e:
        if health_status.mark_login_required(str(e)):
            NotificationManager().send_login_required_notification(str(e))
        return jsonify({"error": str(e), "status": "login_required"}), 409
    except AuthenticationError as e:
        app.logger.error("Login test failed: %s", e)
        return jsonify({"error": f"Login fehlgeschlagen: {e}"}), 401
    except Exception as e:
        app.logger.exception("Login test failed unexpectedly")
        return jsonify({"error": f"Unerwarteter Fehler: {e}"}), 500


@app.post("/api/browser/confirm")
def confirm_browser_login():
    if Config.EXECUTION_MODE == "desktop" or not Config.BROWSER_URL:
        return jsonify({"error": "Kein interaktiver Browser konfiguriert"}), 400
    try:
        with WebDriverManager.browser_session(blocking=False) as driver:
            Authenticator(driver).confirm_login()
            health_status.clear_login_required()
            health_status.mark_resumed()
            health_status.request_run()
        return jsonify({"message": "Anmeldung bestätigt. Der Bot wird fortgesetzt."})
    except BrowserBusyError as e:
        return jsonify({"error": str(e)}), 409
    except LoginRequiredError as e:
        if health_status.mark_login_required(str(e)):
            NotificationManager().send_login_required_notification(str(e))
        return jsonify({"error": str(e), "status": "login_required"}), 409
    except AuthenticationError as e:
        app.logger.error("Login confirmation failed: %s", e)
        return jsonify({"error": str(e)}), 401
    except Exception as e:
        app.logger.exception("Login confirmation failed unexpectedly")
        return jsonify({"error": f"Unerwarteter Fehler: {e}"}), 500


@app.post("/test-pushover")
def test_pushover():
    try:
        Config.reload_from_env()
        if not Config.PUSHOVER_USER_KEY or not Config.PUSHOVER_API_TOKEN:
            return jsonify({
                "error": "Fehlende Pushover-Daten: PUSHOVER_USER_KEY und PUSHOVER_API_TOKEN"
            }), 400

        payload = request.get_json(silent=True) or {}
        message = payload.get("message") or "Testnachricht vom Kicktipp Bot"

        data = {
            "token": Config.PUSHOVER_API_TOKEN,
            "user": Config.PUSHOVER_USER_KEY,
            "message": message,
            "title": "Kicktipp Bot (Test)",
        }
        if Config.PUSHOVER_DEVICE:
            data["device"] = Config.PUSHOVER_DEVICE
        if Config.PUSHOVER_PRIORITY:
            data["priority"] = Config.PUSHOVER_PRIORITY
        if Config.PUSHOVER_SOUND:
            data["sound"] = Config.PUSHOVER_SOUND

        response = requests.post(
            "https://api.pushover.net/1/messages.json", data=data, timeout=10
        )
        response.raise_for_status()
        return jsonify({"message": "Pushover-Test gesendet"})

    except requests.RequestException as e:
        return jsonify({"error": f"Pushover-Fehler: {e}"}), 502
    except Exception as e:
        return jsonify({"error": f"Unerwarteter Fehler: {e}"}), 500


@app.get("/api/status")
def api_status():
    """Proxy to internal health server — avoids browser cross-origin issues."""
    try:
        r = requests.get(f"http://localhost:{HEALTH_PORT}/status", timeout=3)
        return app.response_class(r.content, status=r.status_code, mimetype="application/json")
    except Exception:
        return jsonify({"status": "unreachable", "paused": False, "last_tips": [], "next_run_at": None}), 503


@app.post("/api/pause")
def api_pause():
    health_status.mark_paused()
    return jsonify({"status": "paused"})


@app.post("/api/resume")
def api_resume():
    health_status.mark_resumed()
    return jsonify({"status": "resumed"})


@app.post("/api/run")
def api_run():
    """Trigger an immediate bot run, breaking out of the current sleep cycle."""
    if Config.EXECUTION_MODE == "desktop" and health_status.desktop_attention:
        return jsonify({"error": "Bitte zuerst im Erweiterungs-Popup nach manueller Prüfung fortsetzen"}), 409
    if health_status.paused:
        health_status.paused = False
    health_status.request_run()
    return jsonify({"status": "run_requested"})


@app.get("/desktop-extension.zip")
def download_desktop_extension():
    source = Path(__file__).resolve().parents[2] / "browser-extension"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in ("manifest.json", "common.js", "content.js", "background.js", "popup.html", "popup.js"):
            archive.write(source / name, "browser-extension/" + name)
    buffer.seek(0)
    return send_file(
        buffer, mimetype="application/zip", as_attachment=True,
        download_name="kicktipp-desktop-extension.zip",
    )

def run_config_ui() -> None:
    _ensure_config_file(CONFIG_FILE_PATH)
    app.run(host="0.0.0.0", port=CONFIG_UI_PORT, debug=False)
