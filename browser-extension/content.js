"use strict";

(() => {
    const documentId = crypto.randomUUID();
    let scannedJob = null;
    let submittedJob = null;

    function tableFor(job) {
        const expected = new URL(KicktippDesktop.jobUrl(job.url));
        if (location.origin !== expected.origin ||
            location.pathname.replace(/\/$/, "") !== expected.pathname) {
            throw new Error("Bitte im Bot-Tab anmelden bzw. die Sicherheitspruefung bestaetigen.");
        }
        const loggedIn = Array.from(document.querySelectorAll("a")).some(link =>
            /logout|abmelden/i.test(link.getAttribute("href") || "") ||
            /\b(Logout|Abmelden)\b/i.test(link.textContent)
        );
        const table = document.getElementById("tippabgabeSpiele");
        if (!loggedIn || !table || !table.closest("form")) {
            throw new Error("Keine angemeldete Tippseite gefunden. Bitte Login/Sicherheitspruefung manuell pruefen.");
        }
        return table;
    }

    function unsaved(form, allowed = new Set()) {
        return Array.from(form.elements).some(input => {
            if (allowed.has(input.name) || input.disabled) return false;
            if (input instanceof HTMLSelectElement) {
                return Array.from(input.options).some(option => option.selected !== option.defaultSelected);
            }
            if (input instanceof HTMLInputElement) {
                if (["hidden", "submit", "button"].includes(input.type)) return false;
                if (["checkbox", "radio"].includes(input.type)) return input.checked !== input.defaultChecked;
            }
            return typeof input.defaultValue === "string" && input.value !== input.defaultValue;
        });
    }

    function quotesOf(row) {
        const values = {};
        for (const quote of row.querySelectorAll("a.quote, span.quote")) {
            const label = quote.querySelector(".quote-label");
            const value = quote.querySelector(".quote-text");
            if (label && value) values[label.textContent.trim().toUpperCase()] = value.textContent.trim();
        }
        if (["1", "X", "2"].every(label => values[label])) {
            return ["1", "X", "2"].map(label => values[label]);
        }
        const legacy = row.querySelector("a.quote-link");
        if (legacy) {
            const parts = legacy.textContent.replace(/^\s*Quote:\s*/i, "").split(/\s*[\/|]\s*/);
            if (parts.length === 3) return parts.map(part => part.trim());
        }
        return null;
    }

    function scan(job) {
        const table = tableFor(job);
        if (unsaved(table.closest("form"))) {
            throw new Error("Der Bot-Tab hat ungespeicherte Eingaben. Bitte speichern oder verwerfen.");
        }
        let lastTime = "";
        let lastDate = "";
        const games = [];
        for (const row of table.querySelectorAll("tbody tr")) {
            if (row.classList.contains("rowheader")) {
                const full = KicktippDesktop.dateTime(row.textContent);
                const date = row.textContent.match(/\d{1,2}\.\d{1,2}\.\d{2}(?:\d{2})?/);
                if (date) lastDate = date[0];
                lastTime = full;
                continue;
            }
            if (!row.classList.contains("datarow")) continue;
            const home = row.querySelector('input[name*="heimTipp"]');
            const away = row.querySelector('input[name*="gastTipp"]');
            if (!home && !away) continue;
            if (!home || !away) throw new Error("Unvollstaendige Tippfelder auf der Seite.");
            if (home.disabled || away.disabled || home.readOnly || away.readOnly) continue;
            const cell = row.cells[0];
            if (cell && !cell.classList.contains("hide") && !cell.hidden) {
                const full = KicktippDesktop.dateTime(cell.textContent);
                const clock = cell.textContent.match(/\d{1,2}:\d{2}/);
                if (full) {
                    lastTime = full;
                    lastDate = full.split(" ")[0];
                } else if (lastDate && clock) {
                    lastTime = lastDate + " " + clock[0];
                } else if (cell.textContent.trim()) {
                    lastTime = "";
                }
            }
            games.push({
                home_field: home.name, away_field: away.name,
                home_value: home.value, away_value: away.value,
                home_team: row.cells[1] ? row.cells[1].textContent.trim() : "",
                away_team: row.cells[2] ? row.cells[2].textContent.trim() : "",
                time_text: lastTime, quotes: quotesOf(row),
            });
        }
        scannedJob = job.id;
        return {games};
    }

    function fieldsFor(table, tip) {
        const home = Array.from(table.querySelectorAll("input")).find(input => input.name === tip.home_field);
        const away = Array.from(table.querySelectorAll("input")).find(input => input.name === tip.away_field);
        if (!home || !away || home === away || home.closest("tr") !== away.closest("tr") ||
            home.disabled || away.disabled || home.readOnly || away.readOnly) {
            throw new Error("Tippfelder haben sich geaendert. Es wurde nichts abgesendet.");
        }
        const row = home.closest("tr");
        if (row.cells[1].textContent.trim() !== tip.home_team ||
            row.cells[2].textContent.trim() !== tip.away_team) {
            throw new Error("Spielzuordnung hat sich geaendert.");
        }
        return [home, away];
    }

    async function scanReady(job) {
        const deadline = Date.now() + 15000;
        let result;
        do {
            result = scan(job);
            if (result.games.every(game => game.quotes !== null)) return result;
            await new Promise(resolve => setTimeout(resolve, 250));
        } while (Date.now() < deadline);
        return result;
    }

    function apply(plan) {
        if (scannedJob !== plan.id) throw new Error("Die Seite wurde seit dem Lesen veraendert.");
        const table = tableFor(plan);
        const form = table.closest("form");
        if (unsaved(form)) throw new Error("Zwischenzeitlich wurden Eingaben manuell geaendert.");
        const fields = plan.tips.map(tip => {
            const pair = fieldsFor(table, tip);
            if (pair[0].value !== tip.home_value || pair[1].value !== tip.away_value) {
                throw new Error("Vorhandene Tipps wurden zwischenzeitlich geaendert.");
            }
            if (pair.some((input, side) =>
                input.maxLength > 0 && String(tip.tip[side]).length > input.maxLength)) {
                throw new Error("Tipp ist zu lang fuer das Eingabefeld.");
            }
            return pair;
        });
        fields.forEach((pair, index) => pair.forEach((input, side) => {
            const value = String(plan.tips[index].tip[side]);
            input.value = value;
            input.dispatchEvent(new Event("input", {bubbles: true}));
            input.dispatchEvent(new Event("change", {bubbles: true}));
        }));
        return {filled: plan.tips.map(tip => tip.id)};
    }

    function verify(plan, saved) {
        const table = tableFor(plan);
        for (const tip of plan.tips) {
            const fields = fieldsFor(table, tip);
            if (!fields.every((input, side) => input.value === String(tip.tip[side]) &&
                (!saved || input.defaultValue === input.value))) {
                throw new Error("Gespeicherte Tipps stimmen nicht mit dem Plan ueberein. Bitte manuell pruefen.");
            }
        }
        return {verified: plan.tips.map(tip => tip.id)};
    }

    function submit(plan) {
        if (plan.dry_run || plan.submit_blocker) throw new Error("Absenden ist im Plan deaktiviert.");
        if (submittedJob === plan.id) throw new Error("Dieser Auftrag wurde bereits abgesendet.");
        const table = tableFor(plan);
        const form = table.closest("form");
        const allowed = new Set(plan.tips.flatMap(tip => [tip.home_field, tip.away_field]));
        if (unsaved(form, allowed)) throw new Error("Andere ungespeicherte Eingaben verhindern das Absenden.");
        verify(plan, false);
        const button = form.querySelector('[name="submitbutton"]');
        if (!button || button.disabled || !form.checkValidity()) {
            throw new Error("Speichern ist auf der Tippseite nicht moeglich.");
        }
        submittedJob = plan.id;
        setTimeout(() => button.click(), 0);
        return {clicked: true, documentId};
    }

    chrome.runtime.onMessage.addListener((message, sender, respond) => {
        if (sender.id !== chrome.runtime.id) return;
        try {
            if (message.type === "PING") return respond({documentId, ready: document.readyState === "complete"});
            if (message.type === "DIRTY") {
                return respond({dirty: Array.from(document.forms).some(form => unsaved(form))});
            }
            if (message.type === "SCAN") {
                scanReady(message.job).then(respond, error => respond({error: error.message}));
                return true;
            }
            if (message.type === "APPLY") return respond(apply(message.plan));
            if (message.type === "SUBMIT") return respond(submit(message.plan));
            if (message.type === "VERIFY") return respond(verify(message.plan, true));
        } catch (error) {
            respond({error: error.message});
        }
    });
})();
