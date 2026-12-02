"use strict";

const assert = require("node:assert/strict");
const {
    getReaderProgress,
    getReaderPageCounter,
    getNextSeriesBook,
    getPreferredReaderFormat,
    shouldShowSeriesNavigation,
} = require("../../cps/static/js/reading/epub.js");

const fixedLayoutReader = {
    book: {
        spine: { length: 179, spineItems: new Array(179) },
        locations: {
            length: () => 1,
            locationFromCfi: () => 0,
        },
    },
};

const titlePage = {
    atEnd: false,
    start: { index: 0, percentage: 0, cfi: "epubcfi(/6/2)", displayed: { page: 1, total: 1 } },
    end: { percentage: 0 },
};

const secondPage = {
    atEnd: false,
    start: { index: 1, percentage: 0, cfi: "epubcfi(/6/4)", displayed: { page: 1, total: 1 } },
    end: { percentage: 0 },
};

assert.equal(getReaderProgress(titlePage, fixedLayoutReader), 0);
assert.equal(getReaderProgress(secondPage, fixedLayoutReader), 1);
assert.equal(getReaderPageCounter(titlePage, fixedLayoutReader), "1/179");
assert.equal(getReaderPageCounter(secondPage, fixedLayoutReader), "2/179");
assert.equal(getReaderProgress({ atEnd: true, start: { index: 178 }, end: { percentage: 0 } }, fixedLayoutReader), 100);

const reflowReader = {
    book: {
        spine: { length: 12 },
        locations: {
            length: () => 240,
            locationFromCfi: () => 73,
        },
    },
};

const reflowLocation = {
    atEnd: false,
    start: { index: 3, percentage: 0.31, cfi: "epubcfi(/6/8)" },
    end: { percentage: 0.424 },
};

assert.equal(getReaderProgress(reflowLocation, reflowReader), 42);
assert.equal(getReaderPageCounter(reflowLocation, reflowReader), "73/240");

const seriesData = {
    series_id: 12,
    series_name: "Example / Alternate",
    current_index: "2",
    books: [
        { id: 20, series_index: "4", formats: ["TXT", "EPUB"] },
        { id: 11, series_index: "3", formats: ["PDF", "Kepub"] },
        { id: 9, series_index: "3", formats: ["EPUB"] },
        { id: 8, series_index: "invalid", formats: ["EPUB"] },
    ],
};

assert.equal(getNextSeriesBook({ id: 10, series_index: "2" }, seriesData).id, 9);
assert.equal(getNextSeriesBook({ id: 10, series_index: "bad" }, seriesData), null);
assert.equal(getPreferredReaderFormat(["PDF", "EPUB", "TXT"]), "epub");
assert.equal(getPreferredReaderFormat(["CBZ", "MP3"]), "mp3");
assert.equal(getPreferredReaderFormat([]), null);

assert.equal(shouldShowSeriesNavigation(100, true), true);
assert.equal(shouldShowSeriesNavigation(99, true), false);
assert.equal(shouldShowSeriesNavigation(100, false), false);

console.log("EPUB progress fallback tests passed");
