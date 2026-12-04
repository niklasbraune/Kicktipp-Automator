"use strict";

globalThis.KicktippDesktop = (() => {
    const origin = "https://www.kicktipp.de";

    function jobUrl(value) {
        const url = new URL(value);
        if (url.origin !== origin || url.username || url.password || url.search || url.hash ||
            !/^\/[A-Za-z0-9][A-Za-z0-9_-]{0,99}\/tippabgabe$/.test(url.pathname)) {
            throw new Error("Der Auftrag enthaelt keine erlaubte Kicktipp-Adresse.");
        }
        return url.href;
    }

    function serverUrl(value) {
        const url = new URL(value);
        if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
            url.search || url.hash) {
            throw new Error("Bot-Adresse muss eine HTTP(S)-Adresse ohne Zugangsdaten sein.");
        }
        url.pathname = url.pathname.replace(/\/?$/, "/");
        return url.href;
    }

    function dateTime(text) {
        const match = text.replace(/\s+/g, " ").match(
            /(\d{1,2}\.\d{1,2}\.\d{2}(?:\d{2})?)\s+(\d{1,2}:\d{2})/
        );
        return match ? match[1] + " " + match[2] : "";
    }

    function validatePlan(plan, job) {
        if (plan.id !== job.id || plan.lease !== job.lease || !Array.isArray(plan.tips) ||
            plan.tips.length > 500 || typeof plan.dry_run !== "boolean" ||
            typeof plan.submit_blocker !== "boolean") {
            throw new Error("Ungueltiger Tippplan vom Server.");
        }
        if (jobUrl(plan.url) !== jobUrl(job.url)) throw new Error("Tippplan gehoert zu einer anderen Gruppe.");
        const seen = new Set();
        for (const tip of plan.tips) {
            if (typeof tip.home_field !== "string" || !tip.home_field.includes("heimTipp") ||
                typeof tip.away_field !== "string" || !tip.away_field.includes("gastTipp") ||
                tip.id !== tip.home_field || seen.has(tip.id) ||
                typeof tip.home_value !== "string" || typeof tip.away_value !== "string" ||
                !Array.isArray(tip.tip) || tip.tip.length !== 2 ||
                !tip.tip.every(goal => Number.isInteger(goal) && goal >= 0 && goal <= 99)) {
                throw new Error("Ungueltige oder doppelte Tippfelder im Plan.");
            }
            seen.add(tip.id);
        }
        return plan;
    }

    return {jobUrl, serverUrl, dateTime, validatePlan};
})();
