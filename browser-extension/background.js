"use strict";
importScripts("common.js");

let busy = false;
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

async function settings() {
    await chrome.storage.local.setAccessLevel({accessLevel: "TRUSTED_CONTEXTS"});
    const stored = await chrome.storage.local.get(["server", "token", "client", "active", "tabId"]);
    // Tab IDs can be reused after a browser restart.
    const ownership = await chrome.storage.session.get("ownedTabId");
    if (stored.tabId !== undefined && stored.tabId !== ownership.ownedTabId) {
        delete stored.tabId;
        await chrome.storage.local.remove("tabId");
    }
    if (!stored.client) {
        stored.client = crypto.randomUUID();
        await chrome.storage.local.set({client: stored.client});
    }
    return stored;
}

async function status(message, failed = false) {
    await chrome.storage.local.set({status: message, failed});
    await chrome.action.setBadgeText({text: failed ? "!" : ""});
    await chrome.action.setBadgeBackgroundColor({color: "#c01c00"});
}

async function api(config, path, body) {
    const response = await fetch(config.server + "api/desktop/" + path, {
        method: body === undefined ? "GET" : "POST",
        headers: {
            "Authorization": "Bearer " + config.token,
            "X-Desktop-Client": config.client,
            "Content-Type": "application/json",
        },
        body: body === undefined ? undefined : JSON.stringify(body),
        credentials: "omit", cache: "no-store", redirect: "error",
        signal: AbortSignal.timeout(15000),
    });
    let data;
    try {
        data = await response.json();
    } catch {
        throw new Error("Bot antwortet nicht mit JSON (Adresse/Proxy pruefen).");
    }
    if (!response.ok) {
        const error = new Error(data.error || "Bot-Fehler: HTTP " + response.status);
        error.status = response.status;
        throw error;
    }
    return data;
}

async function message(tabId, payload) {
    const response = await chrome.tabs.sendMessage(tabId, payload);
    if (!response || response.error) throw new Error(response ? response.error : "Keine Antwort vom Kicktipp-Tab.");
    return response;
}

async function ready(tabId, previousDocument = null) {
    const deadline = Date.now() + 25000;
    let lastError = "Kicktipp-Seite ist nicht bereit.";
    while (Date.now() < deadline) {
        try {
            const result = await message(tabId, {type: "PING"});
            if (result.ready && (!previousDocument || result.documentId !== previousDocument)) return result;
        } catch (error) {
            lastError = error.message;
        }
        await delay(250);
    }
    throw new Error("Seitenwechsel nicht bestaetigt: " + lastError);
}

async function ownedTab(config, job) {
    const url = KicktippDesktop.jobUrl(job.url);
    if (config.tabId !== undefined) {
        let tab;
        try {
            tab = await chrome.tabs.get(config.tabId);
        } catch (error) {
            await status("Vorheriger Bot-Tab nicht nutzbar: " + error.message);
        }
        // Never overwrite manual edits or navigate a repurposed tab.
        if (tab && tab.url && new URL(tab.url).origin === new URL(url).origin) {
            const ping = await ready(tab.id);
            if ((await message(tab.id, {type: "DIRTY"})).dirty) {
                throw new Error("Bot-Tab hat ungespeicherte Eingaben. Bitte zuerst manuell pruefen.");
            }
            await chrome.tabs.update(tab.id, {url});
            await ready(tab.id, ping.documentId);
            return tab.id;
        }
    }
    const tab = await chrome.tabs.create({url, active: false});
    await chrome.storage.local.set({tabId: tab.id});
    await chrome.storage.session.set({ownedTabId: tab.id});
    await ready(tab.id);
    return tab.id;
}

async function saveActive(active) {
    await chrome.storage.local.set({active});
}

async function execute(config, active) {
    const identity = {id: active.job.id, lease: active.job.lease};
    if (active.phase === "complete") {
        await api(config, "complete", {...identity, ...active.receipt});
        await chrome.storage.local.remove("active");
        await status("Auftrag bestaetigt: " + active.receipt.result);
        return;
    }
    if (active.phase === "submitting") {
        const ownership = await chrome.storage.session.get("ownedTabId");
        if (ownership.ownedTabId !== active.tabId) {
            throw new Error("Browser-Sitzung wurde neu gestartet. Gespeicherte Tipps bitte manuell pruefen.");
        }
        // A suspended worker must verify, never click the save button a second time.
        await ready(active.tabId, active.documentId);
        if ((await message(active.tabId, {type: "DIRTY"})).dirty) {
            throw new Error("Bot-Tab hat ungespeicherte Eingaben. Bitte zuerst manuell pruefen.");
        }
        const ping = await message(active.tabId, {type: "PING"});
        await chrome.tabs.update(active.tabId, {url: active.job.url});
        await ready(active.tabId, ping.documentId);
        const refreshed = await message(active.tabId, {type: "PING"});
        await chrome.tabs.reload(active.tabId, {bypassCache: true});
        await ready(active.tabId, refreshed.documentId);
        const verified = await message(active.tabId, {type: "VERIFY", plan: active.plan});
        active.receipt = {result: "saved", verified: verified.verified};
        active.phase = "complete";
        await saveActive(active);
        return execute(config, active);
    }
    if (active.phase !== "reading") {
        throw new Error("Unterbrochener Auftrag: Bitte Bot-Tab pruefen und manuell fortsetzen.");
    }
    active.tabId = await ownedTab(config, active.job);
    await saveActive(active);
    const scan = await message(active.tabId, {type: "SCAN", job: active.job});
    const plan = KicktippDesktop.validatePlan(
        await api(config, "plan", {...identity, games: scan.games}), active.job
    );
    const requestedAt = performance.now();
    const permit = KicktippDesktop.validatePlan(await api(config, "authorize", identity), active.job);
    active.plan = plan;
    active.phase = "applying";
    await saveActive(active);
    if (performance.now() - requestedAt >= permit.remaining_ms) throw new Error("Tippplan ist abgelaufen.");
    if (plan.tips.length) await message(active.tabId, {type: "APPLY", plan});
    if (!plan.tips.length || plan.dry_run || plan.submit_blocker) {
        active.receipt = {
            result: !plan.tips.length ? "no_tips" : plan.dry_run ? "dry_run" : "blocked",
            verified: plan.tips.map(tip => tip.id),
        };
        active.phase = "complete";
        await saveActive(active);
        return execute(config, active);
    }
    if (performance.now() - requestedAt >= permit.remaining_ms) throw new Error("Tippplan ist vor dem Absenden abgelaufen.");
    await api(config, "authorize", identity);
    active.documentId = (await message(active.tabId, {type: "PING"})).documentId;
    active.phase = "submitting";
    await saveActive(active);
    if (performance.now() - requestedAt >= permit.remaining_ms) throw new Error("Tippplan ist vor dem Absenden abgelaufen.");
    await message(active.tabId, {type: "SUBMIT", plan});
    return execute(config, active);
}

async function poll() {
    if (busy) return;
    busy = true;
    let config;
    let active;
    try {
        config = await settings();
        if (!config.server || !config.token) return;
        if (config.active && config.active.phase === "attention") {
            await api(config, "job");
            return;
        }
        active = config.active;
        if (!active) {
            const result = await api(config, "job");
            if (!result.job) {
                await status(result.paused ? "Bot pausiert." : "Verbunden. Warte auf Auftrag.");
                return;
            }
            KicktippDesktop.jobUrl(result.job.url);
            active = {job: result.job, phase: "reading"};
            await saveActive(active);
        }
        await status("Kicktipp-Auftrag wird ausgefuehrt.");
        await execute(config, active);
    } catch (error) {
        await status(error.message, true);
        if (active && active.phase === "complete" && (!error.status || error.status >= 500)) {
            return; // Retry the receipt only, never submit the form again.
        }
        if (active && config) {
            try {
                await api(config, "fail", {
                    id: active.job.id, lease: active.job.lease, error: error.message,
                });
                active.phase = "attention";
                await saveActive(active);
            } catch (reportError) {
                await status(error.message + " / Server nicht bestaetigt: " + reportError.message, true);
            }
        }
    } finally {
        busy = false;
    }
}

async function start() {
    await settings();
    await chrome.alarms.create("poll", {periodInMinutes: 0.5});
}

chrome.runtime.onInstalled.addListener(() => start().catch(error => status(error.message, true)));
chrome.runtime.onStartup.addListener(() => start().catch(error => status(error.message, true)));
chrome.alarms.onAlarm.addListener(alarm => {
    if (alarm.name === "poll") poll();
});
chrome.runtime.onMessage.addListener((request, sender, respond) => {
    if (sender.id !== chrome.runtime.id || sender.url !== chrome.runtime.getURL("popup.html")) return;
    if (request.type === "POLL") {
        poll().then(() => respond({ok: true}), error => respond({error: error.message}));
        return true;
    }
    if (request.type === "RETRY") {
        (async () => {
            if (busy) throw new Error("Ein Auftrag laeuft noch.");
            const config = await settings();
            await api(config, "retry", {});
            await chrome.storage.local.remove("active");
            await chrome.alarms.create("poll", {when: Date.now() + 10000, periodInMinutes: 0.5});
            await status("Pruefung angefordert. Warte auf Server.");
            respond({ok: true});
        })().catch(error => respond({error: error.message}));
        return true;
    }
});
