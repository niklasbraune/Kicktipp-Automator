"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const {webcrypto} = require("node:crypto");
const {performance} = require("node:perf_hooks");

const source = path.join(__dirname, "..", "browser-extension");

function common() {
    const context = vm.createContext({URL, Set});
    vm.runInContext(fs.readFileSync(path.join(source, "common.js"), "utf8"), context);
    return context.KicktippDesktop;
}

test("jobs cannot navigate another origin or account/logout URLs", () => {
    const helpers = common();
    assert.equal(helpers.jobUrl("https://www.kicktipp.de/league/tippabgabe"),
        "https://www.kicktipp.de/league/tippabgabe");
    for (const url of ["https://untrusted.example/league/tippabgabe",
        "https://www.kicktipp.de/info/profil/logout", "http://www.kicktipp.de/league/tippabgabe",
        "https://www.kicktipp.de/league/tippabgabe?redirect=other"]) {
        assert.throws(() => helpers.jobUrl(url));
    }
    assert.throws(() => helpers.serverUrl("https://user:password@host.example/"));
});

test("quote date text can include whitespace and weekdays without inventing missing times", () => {
    const helpers = common();
    assert.equal(helpers.dateTime("Freitag 04.12.2026\n 20:30"), "04.12.2026 20:30");
    assert.equal(helpers.dateTime("18. Spieltag"), "");
});

function worker(stored, fetch, tabs, session = {}) {
    const context = vm.createContext({
        URL, Set, performance, AbortSignal, fetch, crypto: webcrypto,
        setTimeout, clearTimeout, console,
        chrome: {
            storage: {session: {
                async get() { return structuredClone(session); },
                async set(data) { Object.assign(session, structuredClone(data)); },
            }, local: {
                async setAccessLevel() {},
                async get() { return structuredClone(stored); },
                async set(data) { Object.assign(stored, structuredClone(data)); },
                async remove(key) { delete stored[key]; },
            }},
            action: {async setBadgeText() {}, async setBadgeBackgroundColor() {}},
            tabs,
            alarms: {onAlarm: {addListener() {}}, async create() {}},
            runtime: {
                id: "test-extension", onInstalled: {addListener() {}},
                getURL: resource => "chrome-extension://test-extension/" + resource,
                onStartup: {addListener() {}},
                onMessage: {addListener(listener) { context.messageListener = listener; }},
            },
        },
    });
    context.importScripts = name => vm.runInContext(
        fs.readFileSync(path.join(source, name), "utf8"), context
    );
    vm.runInContext(fs.readFileSync(path.join(source, "background.js"), "utf8"), context);
    return context;
}

test("a lost receipt response retries acknowledgement, never submission", async () => {
    const stored = {
        server: "https://bot.example/", token: "test-token-not-a-real-secret-value", client: "test-client-id-long-enough",
        active: {job: {id: "test-job", lease: "test-lease"}, phase: "complete",
            receipt: {result: "saved", verified: ["heimTipp[1]"]}},
    };
    const urls = [];
    const context = worker(stored, async url => {
        urls.push(url);
        if (urls.length === 1) throw new Error("Network unavailable");
        return {ok: true, async json() { return {message: "confirmed"}; }};
    }, {sendMessage() { throw new Error("Must not touch the page again"); }});
    await context.poll();
    assert.equal(stored.active.phase, "complete");
    await context.poll();
    assert.equal(stored.active, undefined);
    assert.deepEqual(urls, ["https://bot.example/api/desktop/complete", "https://bot.example/api/desktop/complete"]);
});

test("a suspended submission verifies a cache-bypassed page without another save", async () => {
    const stored = {
        server: "https://bot.example/", token: "test-token-value", client: "test-client-id-long-enough",
        active: {
            job: {id: "job", lease: "lease", url: "https://www.kicktipp.de/league/tippabgabe"},
            phase: "submitting", tabId: 7, documentId: "before-save", plan: {},
        },
    };
    let document = 1;
    let verified = 0;
    const context = worker(stored, async url => {
        assert.equal(url, "https://bot.example/api/desktop/complete");
        return {ok: true, async json() { return {}; }};
    }, {
        async sendMessage(id, payload) {
            assert.equal(id, 7);
            if (payload.type === "PING") return {ready: true, documentId: String(document)};
            if (payload.type === "DIRTY") return {dirty: false};
            assert.equal(payload.type, "VERIFY");
            verified++;
            return {verified: ["heimTipp[1]"]};
        },
        async update() { document++; },
        async reload(id, options) {
            assert.equal(id, 7);
            assert.equal(options.bypassCache, true);
            document++;
        },
    }, {ownedTabId: 7});
    await context.poll();
    assert.equal(verified, 1);
    assert.equal(stored.active, undefined);
});

test("browser restart cannot reuse a stale tab ID and navigate an unrelated user tab", async () => {
    const stored = {
        server: "https://bot.example/", token: "test-token-value", client: "test-client-id-long-enough",
        tabId: 7,
        active: {job: {id: "job", lease: "lease"}, phase: "submitting", tabId: 7},
    };
    let touched = 0;
    const context = worker(stored, async url => {
        assert.equal(url, "https://bot.example/api/desktop/fail");
        return {ok: true, async json() { return {}; }};
    }, {
        async sendMessage() { touched++; return {}; },
        async update() { touched++; },
    });
    await context.poll();
    assert.equal(touched, 0);
    assert.equal(stored.tabId, undefined);
    assert.equal(stored.active.phase, "attention");
});

test("a server-supplied hostile job is rejected before opening a tab", async () => {
    const stored = {server: "https://bot.example/", token: "test-token-value", client: "test-client-id-long-enough"};
    const context = worker(stored, async () => ({
        ok: true, async json() { return {job: {id: "job", lease: "lease", url: "https://untrusted.example/"}}; },
    }), {create() { throw new Error("Must not open an untrusted tab"); }});
    await context.poll();
    assert.equal(stored.failed, true);
    assert.match(stored.status, /erlaubte Kicktipp-Adresse/);
    assert.equal(stored.active, undefined);
});

test("only the extension settings page can request a poll, including when opened in a tab", async () => {
    let requests = 0;
    const context = worker({
        server: "https://bot.example/", token: "test-token-value", client: "test-client-id-long-enough",
    }, async () => {
        requests++;
        return {ok: true, async json() { return {job: null}; }};
    }, {});
    assert.equal(context.messageListener({type: "POLL"}, {
        id: "test-extension", url: "https://www.kicktipp.de/league/tippabgabe", tab: {id: 1},
    }, () => assert.fail("Content scripts must not invoke the authenticated API")), undefined);
    assert.equal(requests, 0);
    const response = await new Promise(resolve => {
        assert.equal(context.messageListener({type: "POLL"}, {
            id: "test-extension", url: "chrome-extension://test-extension/popup.html", tab: {id: 2},
        }, resolve), true);
    });
    assert.equal(response.ok, true);
    assert.equal(requests, 1);
});
