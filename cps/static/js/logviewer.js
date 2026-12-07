/* This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
 *    Copyright (C) 2018 OzzieIsaacs
 *
 *  This program is free software: you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation, either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program. If not, see <http://www.gnu.org/licenses/>.
 */

var refreshIntervalMs = 10000;
var currentLogType = null;
var currentFilter = "all";
var logLines = [];
var reloadTimerId = null;

// Upon loading load the logfile for the first option (event log)
$(function() {
    if (!$("#log_group input").length) {
        return;
    }

    currentLogType = $("#log_group input[type='radio']:checked").val();
    $("#log_group input").on("change", function() {
        currentLogType = $("#log_group input[type='radio']:checked").val();
        fetchAndRenderLog();
    });

    $("#log_filter_group .log-filter-btn").on("click", function() {
        var renderer = document.getElementById("renderer");
        var scrollTop = renderer ? renderer.scrollTop : 0;
        var scrollHeight = renderer ? renderer.scrollHeight : 0;
        currentFilter = ($(this).data("filter") || "all").toString().toLowerCase();
        updateFilterButtons();
        renderLogLines(scrollTop, scrollHeight);
    });

    updateFilterButtons();
    fetchAndRenderLog();
    startAutoReload();
});

function startAutoReload() {
    if (reloadTimerId !== null) {
        clearInterval(reloadTimerId);
    }
    reloadTimerId = setInterval(function() {
        if (currentLogType !== null) {
            fetchAndRenderLog();
        }
    }, refreshIntervalMs);
}

function updateFilterButtons() {
    $("#log_filter_group .log-filter-btn").each(function() {
        var $button = $(this);
        var isActive = ($button.data("filter") || "all").toString().toLowerCase() === currentFilter;
        $button.toggleClass("active", isActive);
        $button.attr("aria-pressed", isActive ? "true" : "false");
    });
}

// Handle reloading of the log file and display the content
function fetchAndRenderLog() {
    var renderer = document.getElementById("renderer");
    if (!renderer || currentLogType === null) {
        return;
    }

    var scrollTop = renderer.scrollTop;
    var scrollHeight = renderer.scrollHeight;
    if (!renderer.dataset.initialized) {
        renderer.innerHTML = "loading ...";
    }

    $.ajax({
        url: getPath() + "/ajax/log/" + currentLogType,
        datatype: "text",
        cache: false
    })
        .done(function(data) {
            logLines = (data || "").split("\n");
            renderLogLines(scrollTop, scrollHeight);
            renderer.dataset.initialized = "true";
        });
}

function lineMatchesFilter(line) {
    if (currentFilter === "all") {
        return true;
    }
    if (currentFilter === "debug") {
        return /\bDEBUG\b/i.test(line);
    }
    if (currentFilter === "warning") {
        return /\bWARNING\b/i.test(line);
    }
    if (currentFilter === "info") {
        return /\bINFO\b/i.test(line);
    }
    if (currentFilter === "error") {
        return /\bERROR\b/i.test(line);
    }
    return true;
}

function renderLogLines(previousScrollTop, previousScrollHeight) {
    var renderer = document.getElementById("renderer");
    var isAtBottomBefore = false;
    var maxPreviousScrollTop;
    if (!renderer) {
        return;
    }

    if (typeof previousScrollTop === "number" && typeof previousScrollHeight === "number") {
        isAtBottomBefore = previousScrollTop + renderer.clientHeight >= previousScrollHeight - 1;
    }

    $("#renderer").text("");
    for (var i = 0; i < logLines.length; i++) {
        if (lineMatchesFilter(logLines[i])) {
            $("#renderer").append("<div>" + _sanitize(logLines[i]) + "</div>");
        }
    }

    if (typeof previousScrollTop === "number") {
        if (isAtBottomBefore) {
            renderer.scrollTop = renderer.scrollHeight;
            return;
        }
        maxPreviousScrollTop = Math.max(renderer.scrollHeight - renderer.clientHeight, 0);
        renderer.scrollTop = Math.min(previousScrollTop, maxPreviousScrollTop);
    }
}


function _sanitize(t) {
    t = t
        .replace(/&/g, "&amp;")
        .replace(/ /g, "&nbsp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    return t;
}
