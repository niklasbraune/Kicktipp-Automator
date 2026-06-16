"""Web UI for configuring .env values and testing tip calculation."""

import os
from datetime import datetime
from typing import Dict, List

import requests
from flask import Flask, request, redirect, url_for, jsonify

from .models.game import Game
from .core.authentication import Authenticator, AuthenticationError
from .webdriver.webdriver_manager import WebDriverManager
from .config import Config

app = Flask(__name__)

UI_VERSION = "1.1.0"

CONFIG_FILE_PATH = os.getenv("CONFIG_FILE_PATH", "config.json")
CONFIG_UI_PORT = int(os.getenv("CONFIG_UI_PORT", "8000"))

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

TIP_SCHEMA_OPTIONS = ["balanced", "conservative", "drawish", "aggressive", "optimized"]
TIP_SCHEMA_LABELS = {
    "balanced": "Balanced – ausgewogen",
    "conservative": "Conservative – defensiv",
    "drawish": "Drawish – unentschieden-lastig",
    "aggressive": "Aggressive – torreich",
    "optimized": "Optimized – datenbasiert (2. Liga)",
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

# Logically grouped sections, rendered as cards in the order defined here.
SECTIONS = [
    (
        "zugangsdaten",
        "Zugangsdaten",
        "Login-Daten für deine Kicktipp-Gruppe.",
        ["KICKTIPP_EMAIL", "KICKTIPP_PASSWORD", "KICKTIPP_NAME_OF_COMPETITION"],
    ),
    (
        "zeitsteuerung",
        "Zeitsteuerung",
        "Wann und wie oft der Bot aktiv wird.",
        ["KICKTIPP_HOURS_UNTIL_GAME", "KICKTIPP_RUN_EVERY_X_MINUTES", "TZ"],
    ),
    (
        "verhalten",
        "Verhalten & Tipp‑Schema",
        "Tippstrategie und Sicherheitsschalter.",
        ["TIP_SCHEMA", "OVERWRITE_TIPS", "DRY_RUN", "SUBMIT_BLOCKER"],
    ),
    (
        "benachrichtigungen",
        "Benachrichtigungen",
        "Push-Nachrichten via Pushover, sobald der Bot tippt.",
        ["PUSHOVER_USER_KEY", "PUSHOVER_API_TOKEN", "PUSHOVER_DEVICE", "PUSHOVER_PRIORITY", "PUSHOVER_SOUND"],
    ),
]

NAV_ITEMS = [
    ("zugangsdaten", "Zugangsdaten"),
    ("zeitsteuerung", "Zeitsteuerung"),
    ("verhalten", "Verhalten & Schema"),
    ("benachrichtigungen", "Benachrichtigungen"),
    ("quoten-test", "Quoten-Test"),
    ("pushover-test", "Pushover-Test"),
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
    req_marker = ' <span class="req">*</span>' if key in REQUIRED_KEYS else ""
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
) -> str:
    fields_html = "".join(_render_field(k, values, missing_required) for k in keys)

    extra = ""
    if section_id == "zugangsdaten":
        extra = (
            '<div class="actions">'
            '<button class="btn btn-outline" type="button" id="login-test-btn">Login testen</button>'
            '</div>'
            '<div id="login-test-result" class="alert" style="display:none;margin-top:10px;"></div>'
        )

    return f"""
    <section id="{section_id}" class="card">
        <div class="card-header">
            <div>
                <strong>{title}</strong>
                <div class="notice">{subtitle}</div>
            </div>
        </div>
        <div class="card-body">
            <div class="form-grid">{fields_html}</div>
            {extra}
        </div>
    </section>
    """


STYLE = """
<style>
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
        --shadow: 0 10px 30px rgba(0,0,0,0.25);
        --brand-red: #c0392b;
        --brand-red-dark: #962e22;
        --sidebar-active-bg: rgba(192,57,43,0.14);
    }
    @media (prefers-color-scheme: light) {
        :root {
            --bg: #f5f7fb;
            --card: #ffffff;
            --text: #0c1324;
            --muted: #5b6780;
            --accent: #2563eb;
            --accent-2: #059669;
            --danger: #dc2626;
            --warn: #d97706;
            --border: rgba(10,20,40,0.08);
            --shadow: 0 10px 30px rgba(10,20,40,0.12);
            --sidebar-active-bg: rgba(192,57,43,0.08);
        }
    }
    * { box-sizing: border-box; }
    body {
        margin: 0;
        font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif;
        background: var(--bg);
        color: var(--text);
    }

    .topbar {
        background: linear-gradient(135deg, var(--brand-red), var(--brand-red-dark));
        color: #fff;
        padding: 16px 24px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        box-shadow: var(--shadow);
    }
    .brand { font-size: 22px; font-weight: 800; letter-spacing: 0.2px; }
    .brand span { font-weight: 400; opacity: 0.85; }
    .status-pill {
        display: flex; align-items: center; gap: 8px;
        background: rgba(255,255,255,0.18);
        padding: 7px 14px; border-radius: 999px;
        font-size: 13px; font-weight: 600;
    }
    .status-dot { width: 8px; height: 8px; border-radius: 50%; background: #fff; }
    .status-pill.status-success { background: rgba(54,211,153,0.3); }
    .status-pill.status-success .status-dot { background: #1fa97c; }
    .status-pill.status-warn { background: rgba(255,209,102,0.3); }
    .status-pill.status-warn .status-dot { background: #b97a06; }
    .status-pill.status-danger { background: rgba(255,123,123,0.3); }
    .status-pill.status-danger .status-dot { background: #c23a3a; }

    .subheader {
        background: var(--card);
        border-bottom: 1px solid var(--border);
        padding: 12px 24px;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 12px;
        flex-wrap: wrap;
    }
    .subheader .page-title { font-weight: 700; font-size: 16px; }
    .subheader .meta { color: var(--muted); font-size: 13px; display: flex; gap: 16px; flex-wrap: wrap; }

    .layout {
        display: flex;
        max-width: 1280px;
        margin: 0 auto;
        gap: 24px;
        padding: 24px;
        align-items: flex-start;
    }
    .sidebar {
        width: 230px;
        flex-shrink: 0;
        position: sticky;
        top: 24px;
        background: var(--card);
        border: 1px solid var(--border);
        border-radius: 14px;
        padding: 10px;
    }
    .nav-item {
        display: flex;
        align-items: center;
        gap: 6px;
        padding: 10px 14px;
        border-radius: 10px;
        color: var(--text);
        text-decoration: none;
        font-size: 14px;
        border-left: 3px solid transparent;
        margin-bottom: 2px;
    }
    .nav-item:hover { background: rgba(127,127,127,0.08); }
    .nav-item.active {
        border-left-color: var(--brand-red);
        background: var(--sidebar-active-bg);
        color: var(--brand-red);
        font-weight: 700;
    }
    .dot-alert { width: 7px; height: 7px; border-radius: 50%; background: var(--danger); margin-left: auto; }

    .content { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 20px; }

    .card { background: var(--card); border: 1px solid var(--border); border-radius: 16px; box-shadow: var(--shadow); }
    .card-header { padding: 18px 20px; border-bottom: 1px solid var(--border); }
    .card-body { padding: 20px; }

    .alert { padding: 12px 14px; border-radius: 12px; margin-bottom: 14px; border: 1px solid transparent; }
    .alert-danger { background: rgba(255,123,123,0.12); border-color: rgba(255,123,123,0.35); color: var(--danger); }
    .alert-warn { background: rgba(255,209,102,0.12); border-color: rgba(255,209,102,0.35); color: var(--warn); }
    .alert-success { background: rgba(54,211,153,0.12); border-color: rgba(54,211,153,0.35); color: var(--accent-2); }

    .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; }
    @media (max-width: 900px) { .form-grid { grid-template-columns: 1fr; } }
    .field { display: flex; flex-direction: column; gap: 6px; }
    .field label { font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--muted); }
    .field label .req { color: var(--danger); }
    .field input, .field select {
        width: 100%;
        padding: 10px 12px;
        border-radius: 10px;
        border: 1px solid var(--border);
        background: var(--card);
        color: var(--text);
        outline: none;
    }
    .field select option { color: var(--text); background: var(--card); }
    .field input:focus, .field select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(110,168,254,0.25); }
    .field input.required-missing { border-color: rgba(220,38,38,0.6); box-shadow: 0 0 0 2px rgba(220,38,38,0.15); }

    .switch-group { display: inline-flex; border: 1px solid var(--border); border-radius: 10px; overflow: hidden; width: fit-content; }
    .switch-input { display: none; }
    .switch-label { padding: 9px 18px; font-size: 13px; font-weight: 600; cursor: pointer; color: var(--muted); transition: background .15s, color .15s; }
    .switch-label.switch-on { border-right: 1px solid var(--border); }
    .switch-input:checked + .switch-label.switch-on { background: var(--accent-2); color: #06281c; }
    .switch-input:checked + .switch-label.switch-off { background: rgba(127,127,127,0.25); color: var(--text); }

    .actions { display: flex; align-items: center; gap: 12px; margin-top: 16px; flex-wrap: wrap; }
    .btn {
        padding: 10px 16px; border-radius: 12px; border: 1px solid transparent;
        font-weight: 600; cursor: pointer;
        background: linear-gradient(135deg, var(--accent), #8ab4ff);
        color: #0b1020;
    }
    .btn-outline { background: transparent; color: var(--text); border-color: var(--border); }
    .notice { color: var(--muted); font-size: 12px; }

    .test-form { display: grid; gap: 10px; }
    .checkbox { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .checkbox label { display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--text); }

    @media (max-width: 860px) {
        .layout { flex-direction: column; padding: 16px; }
        .sidebar { width: 100%; position: static; }
        .sidebar nav { display: flex; gap: 4px; overflow-x: auto; }
        .nav-item { border-left: none; border-bottom: 3px solid transparent; white-space: nowrap; }
        .nav-item.active { border-left-color: transparent; border-bottom-color: var(--brand-red); }
    }
</style>
"""

SCRIPT = """
<script>
(function () {
    const form = document.getElementById('test-form');
    const result = document.getElementById('test-result');

    form.addEventListener('submit', async (e) => {
        e.preventDefault();
        result.style.display = 'none';
        result.className = 'alert';

        const formData = new FormData(form);
        try {
            const res = await fetch('/test', { method: 'POST', body: formData });
            const data = await res.json();

            if (!res.ok || data.error) {
                result.classList.add('alert-danger');
                result.textContent = data.error || 'Unbekannter Fehler';
                result.style.display = 'block';
                return;
            }

            const tip = data.tip ? data.tip[0] + ' : ' + data.tip[1] : '-';
            const lines = [
                'Spiel: ' + data.home_team + ' vs ' + data.away_team,
                'Schema: ' + data.schema,
                'Quoten: ' + (Array.isArray(data.quotes) ? data.quotes.join(' / ') : data.quotes),
                'Ergebnis-Tipp: ' + tip,
                'Submit-Blocker: ' + (data.submit_blocker ? 'aktiv' : 'inaktiv')
            ];

            result.classList.add('alert-warn');
            result.innerHTML = '<strong>Test-Ergebnis</strong><br/>' + lines.join('<br/>');
            result.style.display = 'block';
        } catch (err) {
            result.classList.add('alert-danger');
            result.textContent = 'Fehler beim Test: ' + err;
            result.style.display = 'block';
        }
    });

    const pushBtn = document.getElementById('pushover-test-btn');
    const pushResult = document.getElementById('pushover-test-result');
    const pushMessage = document.getElementById('pushover-test-message');

    pushBtn.addEventListener('click', async () => {
        pushResult.style.display = 'block';
        pushResult.className = 'alert alert-warn';
        pushResult.textContent = 'Testbenachrichtigung wird gesendet...';

        try {
            const res = await fetch('/test-pushover', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ message: pushMessage.value || '' })
            });
            const data = await res.json();
            if (!res.ok || data.error) {
                pushResult.className = 'alert alert-danger';
                pushResult.textContent = data.error || 'Pushover-Test fehlgeschlagen';
                return;
            }
            pushResult.className = 'alert alert-success';
            pushResult.textContent = data.message || 'Pushover-Test gesendet';
        } catch (err) {
            pushResult.className = 'alert alert-danger';
            pushResult.textContent = 'Fehler beim Pushover-Test: ' + err;
        }
    });

    const loginBtn = document.getElementById('login-test-btn');
    const loginResult = document.getElementById('login-test-result');
    if (loginBtn) {
        loginBtn.addEventListener('click', async () => {
            loginResult.style.display = 'block';
            loginResult.className = 'alert alert-warn';
            loginResult.textContent = 'Login wird getestet... (kann einige Sekunden dauern)';

            try {
                const res = await fetch('/test-login', { method: 'POST' });
                const data = await res.json();
                if (!res.ok || data.error) {
                    loginResult.className = 'alert alert-danger';
                    loginResult.textContent = data.error || 'Login-Test fehlgeschlagen';
                    return;
                }
                loginResult.className = 'alert alert-success';
                loginResult.textContent = data.message || 'Login erfolgreich';
            } catch (err) {
                loginResult.className = 'alert alert-danger';
                loginResult.textContent = 'Fehler beim Login-Test: ' + err;
            }
        });
    }

    const statusPill = document.getElementById('bot-status-pill');
    const statusText = document.getElementById('bot-status-text');
    const statusNote = document.getElementById('bot-status-note');
    const lastRunEl = document.getElementById('last-run-text');

    const setStatus = (label, className, note) => {
        if (!statusPill) return;
        statusPill.className = 'status-pill ' + className;
        if (statusText) statusText.textContent = label;
        if (statusNote) statusNote.textContent = note || '';
    };

    const refreshStatus = async () => {
        const host = window.location.hostname;
        const url = 'http://' + host + ':8080/status';
        try {
            const res = await fetch(url, { cache: 'no-store' });
            if (!res.ok) {
                throw new Error('Status nicht verfuegbar');
            }
            const data = await res.json();
            const status = String(data.status || '').toLowerCase();
            let note = data.last_error || '';
            if (note.startsWith('Fehlende Pflichtwerte:')) {
                note = '';
            }

            if (['healthy', 'ready', 'sleeping'].includes(status)) {
                setStatus('Laeuft', 'status-success', note);
            } else if (status === 'waiting') {
                setStatus('Wartet', 'status-warn', note || 'Warte auf Konfiguration');
            } else if (status === 'error') {
                setStatus('Fehler', 'status-danger', note);
            } else if (status === 'starting') {
                setStatus('Startet', '', note);
            } else {
                setStatus('Unbekannt', '', note);
            }

            if (lastRunEl) {
                lastRunEl.textContent = data.last_successful_run
                    ? 'Letzter Lauf: ' + new Date(data.last_successful_run).toLocaleString('de-DE')
                    : 'Noch kein erfolgreicher Lauf';
            }
        } catch (err) {
            setStatus('Gestoppt', 'status-danger', 'Statusserver nicht erreichbar');
            if (lastRunEl) lastRunEl.textContent = '';
        }
    };

    refreshStatus();
    setInterval(refreshStatus, 15000);

    const navItems = document.querySelectorAll('.nav-item');
    const sections = Array.from(navItems)
        .map((a) => document.getElementById(a.dataset.section))
        .filter(Boolean);

    const setActive = (id) => {
        navItems.forEach((a) => a.classList.toggle('active', a.dataset.section === id));
    };

    if (sections.length && 'IntersectionObserver' in window) {
        const observer = new IntersectionObserver(
            (entries) => {
                const visible = entries
                    .filter((e) => e.isIntersecting)
                    .sort((a, b) => b.intersectionRatio - a.intersectionRatio);
                if (visible.length) setActive(visible[0].target.id);
            },
            { rootMargin: '-15% 0px -60% 0px', threshold: [0, 0.25, 0.5, 1] }
        );
        sections.forEach((s) => observer.observe(s));
        setActive(sections[0].id);
    }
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

    missing_required = {k for k in REQUIRED_KEYS if not str(values.get(k, "")).strip()}

    error_block = ""
    if error_message:
        error_block = f"<div class='alert alert-danger'><strong>Fehler:</strong> {error_message}</div>"

    saved_block = ""
    if saved_message:
        saved_block = "<div class='alert alert-success'><strong>Änderungen aktiv</strong> – Konfiguration wurde übernommen.</div>"

    exported_block = ""
    if exported_message:
        exported_block = "<div class='alert alert-success'><strong>.env erstellt</strong> – Datei wurde erzeugt.</div>"

    dry_run_block = ""
    if str(values.get("DRY_RUN", "")).lower() == "true":
        dry_run_block = "<div class='alert alert-warn'><strong>Dry-Run aktiv:</strong> Tipps werden nicht abgesendet.</div>"

    nav_links = []
    for sid, label in NAV_ITEMS:
        dot = '<span class="dot-alert"></span>' if sid == "zugangsdaten" and missing_required else ""
        nav_links.append(f'<a href="#{sid}" class="nav-item" data-section="{sid}">{label}{dot}</a>')
    nav_html = "".join(nav_links)

    sections_html = "".join(
        _render_section(sid, title, subtitle, keys, values, missing_required)
        for sid, title, subtitle, keys in SECTIONS
    )

    schema_test_options = "".join(f'<option value="{o}">{o}</option>' for o in TIP_SCHEMA_OPTIONS)

    body = f"""
        <div class="topbar">
            <div class="brand">kicktipp<span>-bot</span></div>
            <div class="status-pill" id="bot-status-pill">
                <span class="status-dot"></span>
                <span id="bot-status-text">Unbekannt</span>
            </div>
        </div>
        <div class="subheader">
            <div class="page-title">Konfiguration</div>
            <div class="meta">
                <span>v{UI_VERSION}</span>
                <span id="last-run-text">Letzter Lauf: –</span>
                <span id="bot-status-note"></span>
            </div>
        </div>
        <div class="layout">
            <aside class="sidebar">
                <nav>{nav_html}</nav>
            </aside>
            <main class="content">
                {error_block}
                {saved_block}
                {exported_block}
                {dry_run_block}

                <form method="post" action="/save">
                    {sections_html}
                    <div class="actions">
                        <button class="btn" type="submit">Speichern</button>
                        <button class="btn btn-outline" type="reset">Zurücksetzen</button>
                        <button class="btn btn-outline" type="submit" formaction="/export-env">.env erstellen</button>
                    </div>
                    <div class="notice" style="margin-top:8px;">Änderungen werden automatisch übernommen, sobald gespeichert wurde.</div>
                </form>

                <section id="quoten-test" class="card">
                    <div class="card-header">
                        <div>
                            <strong>Quoten-Test</strong>
                            <div class="notice">Dry-Run der Tipp-Berechnung, ohne Selenium-Automation.</div>
                        </div>
                    </div>
                    <div class="card-body">
                        <form class="test-form" method="post" action="/test" id="test-form">
                            <div class="form-grid">
                                <div class="field">
                                    <label>Heimteam</label>
                                    <input name="home_team" value="Team A" />
                                </div>
                                <div class="field">
                                    <label>Auswärtsteam</label>
                                    <input name="away_team" value="Team B" />
                                </div>
                                <div class="field" style="grid-column: 1 / -1;">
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
                            </div>
                            <div class="actions">
                                <button class="btn" type="submit">Test ausführen</button>
                            </div>
                        </form>
                        <div id="test-result" class="alert" style="display:none;margin-top:14px;"></div>
                    </div>
                </section>

                <section id="pushover-test" class="card">
                    <div class="card-header">
                        <div>
                            <strong>Pushover-Test</strong>
                            <div class="notice">Sendet eine Testbenachrichtigung mit den aktuellen Pushover-Daten.</div>
                        </div>
                    </div>
                    <div class="card-body">
                        <div class="form-grid">
                            <div class="field" style="grid-column: 1 / -1;">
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
            </main>
        </div>
    """

    html = f"""<!doctype html>
        <html lang="de">
        <head>
            <meta charset="utf-8"/>
            <meta name="viewport" content="width=device-width, initial-scale=1" />
            <title>Kicktipp Bot - Konfiguration</title>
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
        return redirect(url_for("index", error="Ungültiges TIP_SCHEMA. Erlaubt: balanced, conservative, drawish, aggressive, optimized"))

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
    env_lines = []
    for key in all_keys:
        value = file_values.get(key, "")
        env_lines.append(f"{key}={value}")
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
    try:
        Config.reload_from_env()
        if not Config.validate_required_config():
            return jsonify({
                "error": "Fehlende Pflichtwerte: KICKTIPP_EMAIL, KICKTIPP_PASSWORD, KICKTIPP_NAME_OF_COMPETITION"
            }), 400

        driver = WebDriverManager.create_driver(headless_override=True)
        try:
            authenticator = Authenticator(driver)
            authenticator.login()
            return jsonify({"message": "Login erfolgreich"})
        finally:
            driver.quit()

    except AuthenticationError as e:
        return jsonify({"error": f"Login fehlgeschlagen: {e}"}), 401
    except Exception as e:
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
            "https://api.pushover.net/1/messages.json",
            data=data,
            timeout=10
        )
        response.raise_for_status()
        return jsonify({"message": "Pushover-Test gesendet"})

    except requests.RequestException as e:
        return jsonify({"error": f"Pushover-Fehler: {e}"}), 502
    except Exception as e:
        return jsonify({"error": f"Unerwarteter Fehler: {e}"}), 500


def run_config_ui() -> None:
    _ensure_config_file(CONFIG_FILE_PATH)
    app.run(host="0.0.0.0", port=CONFIG_UI_PORT, debug=False)
