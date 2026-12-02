"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

function createReaderHarness(initialLocation, nextLocation, action, options) {
    options = options || {};
    const calls = [];
    let relocatedHandler;
    let currentLocation = initialLocation;
    let resolveLocationGeneration;
    let modalShown = false;
    const progress = { textContent: "0%", style: {} };
    const pages = { textContent: "", style: {} };

    const nextLink = {
        attr() { return this; },
        removeAttr() { return this; },
        removeClass() { return this; },
        addClass() { return this; },
        show() { return this; },
        hide() { return this; },
    };
    const returnLink = {
        attr() { return this; },
    };
    const modal = {
        find(selector) {
            return selector === "#seriesNavigationNext" ? nextLink : returnLink;
        },
    };
    const dialogEvents = {};
    const dialog = {
        open: false,
        showModal() {
            this.open = true;
            modalShown = true;
        },
        close() {
            this.open = false;
        },
        addEventListener(event, callback) {
            dialogEvents[event] = callback;
        },
    };
    const closeButton = {
        addEventListener(event, callback) {
            dialogEvents["close-" + event] = callback;
        },
    };

    function jquery(selector) {
        if (selector === "input[name='csrf_token']") {
            return { val: () => "csrf-token" };
        }
        if (selector === "#seriesNavigationModal") {
            return modal;
        }
        if (selector === "#seriesNavigationNext") {
            return nextLink;
        }
        if (selector === "#seriesNavigationReturn") {
            return returnLink;
        }
        return {
            remove() { return this; },
            text() { return this; },
            append() { return this; },
            after() { return this; },
            prepend() { return this; },
        };
    }

    jquery.ajax = function(url, options) {
        calls.push({ url: url, method: options.method });
        const data = url === "/series-navigation"
            ? {
                next_book: { url: "/read/2/epub" },
                series_url: "/series/asc/1",
            }
            : { success: true };
        const request = {
            done(callback) {
                callback(data);
                return request;
            },
            fail() {
                return request;
            },
            always(callback) {
                callback();
                return request;
            },
        };
        return request;
    };

    const reader = {
        rendition: {
            themes: { register() {} },
            on(event, callback) {
                if (event === "relocated") {
                    relocatedHandler = callback;
                }
            },
            next() {
                if (action !== "stalled-next") {
                    currentLocation = nextLocation;
                    relocatedHandler(nextLocation);
                    return Promise.resolve();
                }
            },
            prev() {
                currentLocation = nextLocation;
                relocatedHandler(nextLocation);
                return Promise.resolve();
            },
            display() {},
            currentLocation() {
                return currentLocation;
            },
            reportLocation() {
                currentLocation = initialLocation;
                relocatedHandler(initialLocation);
            },
        },
        book: {
            ready: Promise.resolve(),
            spine: { length: 1 },
            package: { metadata: { direction: "ltr" } },
            locations: {
                generate: () => {
                    if (!options.deferLocations) {
                        return Promise.resolve();
                    }
                    return new Promise((resolve) => {
                        resolveLocationGeneration = resolve;
                        setImmediate(() => {
                            currentLocation = initialLocation;
                            if (relocatedHandler) {
                                relocatedHandler(initialLocation);
                            }
                        });
                    });
                },
                length: () => 1,
                locationFromCfi: () => 1,
                save: () => "",
            },
            key: () => "test-book",
        },
        on() {},
    };

    const calibre = {
        filePath: "",
        cssPath: "",
        bookUrl: "",
        bookmark: "",
        useBookmarks: false,
        readStatus: false,
        setReadStatusUrl: "/read-status",
        seriesNavigationUrl: "/series-navigation",
    };
    const storage = new Map();
    const context = {
        window: {},
        document: {
            getElementById(id) {
                if (id === "progress") {
                    return progress;
                }
                if (id === "pages-count") {
                    return pages;
                }
                if (id === "seriesNavigationModal") {
                    return dialog;
                }
                return id === "seriesNavigationClose" ? closeButton : null;
            },
        },
        localStorage: {
            getItem(key) { return storage.get(key) || null; },
            setItem(key, value) { storage.set(key, value); },
        },
        EPUBJS: {},
        calibre,
        ePubReader: () => reader,
        $: jquery,
        themes: { testTheme: { css_path: "" } },
        selectTheme() {},
        console,
        Promise,
        Number,
        Math,
        Object,
        String,
        setTimeout,
    };
    context.window.themes = context.themes;

    const source = fs.readFileSync(
        require.resolve("../../cps/static/js/reading/epub.js"),
        "utf8"
    );
    vm.runInNewContext(source, context);

    return new Promise((resolve) => {
        setImmediate(() => {
            if (action) {
                if (action === "stalled-next") {
                    reader.rendition.next();
                } else {
                    reader.rendition[action]();
                }
            }
            setImmediate(() => resolve({
                calls,
                modalShown,
                dialog,
                dialogEvents,
                next: () => reader.rendition.next(),
                progress,
                releaseGeneration: () => resolveLocationGeneration(),
            }));
        });
    });
}

const initialLocation = {
    atEnd: false,
    start: { index: 0, percentage: 0, cfi: "epubcfi(/6/2)" },
    end: { percentage: 0 },
};
const endLocation = {
    atEnd: false,
    start: { index: 0, percentage: 1, cfi: "epubcfi(/6/2)" },
    end: { percentage: 1 },
};

(async function() {
    const nextResult = await createReaderHarness(initialLocation, endLocation, "next");
    assert.deepEqual(
        nextResult.calls.map((call) => [call.url, call.method]),
        [["/read-status", "post"], ["/series-navigation", "get"]]
    );
    assert.equal(nextResult.modalShown, true);
    nextResult.dialogEvents.click({ target: nextResult.dialog });
    assert.equal(nextResult.dialog.open, false);
    nextResult.next();
    assert.equal(nextResult.dialog.open, true);

    const prevResult = await createReaderHarness(initialLocation, endLocation, "prev");
    assert.deepEqual(prevResult.calls, []);
    assert.equal(prevResult.modalShown, false);

    const restoreResult = await createReaderHarness(endLocation, endLocation, "prev");
    assert.deepEqual(restoreResult.calls, []);
    assert.equal(restoreResult.modalShown, false);

    const lastPageBelow100 = {
        atEnd: false,
        start: { index: 0, percentage: 0.96, cfi: "epubcfi(/6/2)" },
        end: { percentage: 0.96 },
    };
    const stalledEndResult = await createReaderHarness(
        lastPageBelow100,
        lastPageBelow100,
        "stalled-next"
    );
    assert.deepEqual(
        stalledEndResult.calls.map((call) => [call.url, call.method]),
        [["/read-status", "post"], ["/series-navigation", "get"]]
    );

    const reflowLocation = {
        atEnd: false,
        start: { index: 0, percentage: 0.31, cfi: "epubcfi(/6/8)" },
        end: { percentage: 0.424 },
    };
    const slowLocations = await createReaderHarness(
        reflowLocation,
        reflowLocation,
        null,
        { deferLocations: true }
    );
    assert.equal(slowLocations.progress.textContent, "42%");
    slowLocations.releaseGeneration();
    console.log("EPUB reader navigation runtime tests passed");
})().catch((error) => {
    console.error(error);
    process.exitCode = 1;
});
