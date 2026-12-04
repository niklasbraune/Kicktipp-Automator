"use strict";

const serverInput = document.getElementById("server");
const tokenInput = document.getElementById("token");
const statusElement = document.getElementById("status");

function show(message, failed = false) {
    statusElement.textContent = message;
    statusElement.className = failed ? "error" : "";
}

async function refresh() {
    const stored = await chrome.storage.local.get(["status", "failed"]);
    show(stored.status || "Noch nicht verbunden.", stored.failed);
}

chrome.storage.local.get(["server", "token"]).then(stored => {
    serverInput.value = stored.server || "";
    tokenInput.value = stored.token || "";
    return refresh();
}).catch(error => show(error.message, true));
chrome.storage.onChanged.addListener(() => refresh().catch(error => show(error.message, true)));

document.getElementById("settings").addEventListener("submit", async event => {
    event.preventDefault();
    const button = document.getElementById("save");
    button.disabled = true;
    try {
        const server = KicktippDesktop.serverUrl(serverInput.value);
        const token = tokenInput.value.trim();
        if (!/^[A-Za-z0-9_-]{32,128}$/.test(token)) throw new Error("Desktop-Token muss 32-128 URL-sichere Zeichen haben.");
        const granted = await chrome.permissions.request({origins: [new URL(server).origin + "/*"]});
        if (!granted) throw new Error("Zugriff auf deinen Bot wurde nicht erlaubt.");
        const previous = await chrome.storage.local.get(["server", "token", "active"]);
        if (previous.active && (previous.server !== server || previous.token !== token)) {
            throw new Error("Vor dem Wechsel erst den offenen Auftrag manuell pruefen und verwerfen.");
        }
        if (previous.server && new URL(previous.server).origin !== new URL(server).origin) {
            await chrome.permissions.remove({origins: [new URL(previous.server).origin + "/*"]});
        }
        await chrome.storage.local.set({server, token});
        const result = await chrome.runtime.sendMessage({type: "POLL"});
        if (result && result.error) throw new Error(result.error);
        await refresh();
    } catch (error) {
        show(error.message, true);
    } finally {
        button.disabled = false;
    }
});

document.getElementById("poll").addEventListener("click", async () => {
    try {
        const result = await chrome.runtime.sendMessage({type: "POLL"});
        if (result && result.error) throw new Error(result.error);
        await refresh();
    } catch (error) {
        show(error.message, true);
    }
});
document.getElementById("retry").addEventListener("click", async () => {
    if (!confirm("Bot-Tab und gespeicherte Tipps manuell geprueft? Ein unklarer Auftrag wird verworfen, nicht erneut abgesendet.")) return;
    try {
        const result = await chrome.runtime.sendMessage({type: "RETRY"});
        if (result && result.error) throw new Error(result.error);
        await refresh();
    } catch (error) {
        show(error.message, true);
    }
});
