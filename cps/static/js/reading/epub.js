/* global $, calibre, EPUBJS, ePubReader */

var reader;

function getReaderProgress(location, reader) {
    if (location && location.atEnd === true) {
        return 100;
    }

    var endPercentage = location && location.end && Number(location.end.percentage);
    if (Number.isFinite(endPercentage) && endPercentage > 0) {
        return Math.round(endPercentage * 100);
    }

    var startPercentage = location && location.start && Number(location.start.percentage);
    if (Number.isFinite(startPercentage) && startPercentage > 0) {
        return Math.round(startPercentage * 100);
    }

    var startIndex = location && location.start && Number(location.start.index);
    var spineLength = reader && reader.book && reader.book.spine
        ? (reader.book.spine.length || (reader.book.spine.spineItems && reader.book.spine.spineItems.length) || 0)
        : 0;
    if (Number.isInteger(startIndex) && spineLength > 0) {
        var displayed = location.start.displayed;
        var displayedPage = displayed && Number(displayed.page);
        var displayedTotal = displayed && Number(displayed.total);
        var sectionOffset = 0;
        if (Number.isFinite(displayedPage) && Number.isFinite(displayedTotal) && displayedTotal > 0) {
            sectionOffset = (Math.max(displayedPage - 1, 0) / displayedTotal);
        }
        return Math.max(0, Math.min(100, Math.round(((startIndex + sectionOffset) / spineLength) * 100)));
    }

    return 0;
}

function getReaderPageCounter(location, reader) {
    var start = location && location.start;
    var cfi = start && start.cfi;
    var locations = reader && reader.book && reader.book.locations;
    var total = locations
        ? (reader.book.locations.length() || 0)
        : 0;
    var current = cfi && locations && locations.locationFromCfi
        ? (locations.locationFromCfi(cfi) || 0)
        : 0;

    if (total > 1 && current > 0) {
        return current + "/" + total;
    }

    var startIndex = start && Number(start.index);
    var spineLength = reader && reader.book && reader.book.spine
        ? (reader.book.spine.length || (reader.book.spine.spineItems && reader.book.spine.spineItems.length) || 0)
        : 0;
    if (Number.isInteger(startIndex) && spineLength > 0) {
        return (startIndex + 1) + "/" + spineLength;
    }

    if (total > 0) {
        return current + "/" + total;
    }

    return "";
}

function getNextSeriesBook(currentBook, seriesData) {
    var currentIndex = currentBook && Number(currentBook.series_index);
    if (!Number.isFinite(currentIndex) || !seriesData || !Array.isArray(seriesData.books)) {
        return null;
    }

    var candidates = seriesData.books
        .map(function(book) {
            var index = Number(book && book.series_index);
            return { book: book, index: index };
        })
        .filter(function(entry) {
            return entry.book && Number.isFinite(entry.index)
                && entry.index > currentIndex
                && Number.isFinite(Number(entry.book.id));
        })
        .sort(function(left, right) {
            return left.index - right.index || Number(left.book.id) - Number(right.book.id);
        });

    return candidates.length ? candidates[0].book : null;
}

function getPreferredReaderFormat(formats) {
    if (!Array.isArray(formats)) {
        return null;
    }

    var available = formats.map(function(format) {
        return String(format).toLowerCase();
    });
    var preferred = [
        "epub", "kepub", "pdf", "txt", "djvu", "djv",
        "mp3", "mp4", "ogg", "opus", "wav", "flac", "m4a", "m4b",
        "cbz", "cbr", "cbt", "cb7"
    ];

    for (var index = 0; index < preferred.length; index++) {
        if (available.indexOf(preferred[index]) !== -1) {
            return preferred[index];
        }
    }
    return null;
}

function shouldShowSeriesNavigation(progress, explicitNavigationPending) {
    return Number(progress) >= 100 && explicitNavigationPending;
}

if (typeof window !== "undefined") (function () {
    "use strict";

    EPUBJS.filePath = calibre.filePath;
    EPUBJS.cssPath = calibre.cssPath;

    reader = ePubReader(calibre.bookUrl, {
        restore: true,
        bookmarks: calibre.bookmark ? [calibre.bookmark] : [],
    });

    var readerInitialized = false;
    var explicitNavigationPending = false;
    var explicitNavigationAttempted = false;
    var explicitNavigationStartLocation = null;
    var readStatusWriteInFlight = false;

    function markExplicitNavigation() {
        if (!readerInitialized) {
            return;
        }
        explicitNavigationPending = true;
        explicitNavigationAttempted = false;
    }

    function getLocationIdentity(location) {
        var start = location && location.start;
        if (!start) {
            return null;
        }
        var end = location.end || {};
        return JSON.stringify([
            start.cfi || null,
            Number.isFinite(Number(start.index)) ? Number(start.index) : null,
            Number.isFinite(Number(start.percentage)) ? Number(start.percentage) : null,
            end.cfi || null,
            Number.isFinite(Number(end.percentage)) ? Number(end.percentage) : null,
        ]);
    }

    var originalNext = reader.rendition.next.bind(reader.rendition);
    reader.rendition.next = function() {
        markExplicitNavigation();
        explicitNavigationStartLocation = getLocationIdentity(reader.rendition.currentLocation());
        var result = originalNext.apply(null, arguments);
        Promise.resolve(result).then(function() {
            if (!explicitNavigationPending || !explicitNavigationStartLocation) {
                return;
            }
            var currentLocation = reader.rendition.currentLocation();
            if (getLocationIdentity(currentLocation) === explicitNavigationStartLocation) {
                completeExplicitNavigation();
            }
        }, function(error) {
            console.error("Failed to navigate to the next EPUB location", error);
        });
        return result;
    };

    var originalPrev = reader.rendition.prev.bind(reader.rendition);
    reader.rendition.prev = function() {
        return originalPrev.apply(null, arguments);
    };

    var originalDisplay = reader.rendition.display.bind(reader.rendition);
    reader.rendition.display = function() {
        return originalDisplay.apply(null, arguments);
    };

    function showReadStatusFailure(message) {
        var existing = $("#flash_read_status");
        if (existing.length) {
            existing.remove();
        }
        var alert = $('<div id="flash_read_status" class="alert alert-danger"></div>').text(message);
        var row = $('<div class="row row-fluid text-center"></div>').append(alert);
        if ($(".navbar").length) {
            $(".navbar").after(row);
        } else {
            $("body").prepend(row);
        }
    }

    function setFinishedStatus() {
        if (calibre.readStatus || readStatusWriteInFlight || explicitNavigationAttempted) {
            return;
        }
        explicitNavigationAttempted = true;
        readStatusWriteInFlight = true;
        var csrftoken = $("input[name='csrf_token']").val();
        $.ajax(calibre.setReadStatusUrl, {
            method: "post",
            data: { read_status: "true" },
            headers: { "X-CSRFToken": csrftoken },
        }).done(function() {
            calibre.readStatus = true;
        }).fail(function(xhr) {
            var message = "Read status could not be updated";
            if (xhr && xhr.responseJSON && xhr.responseJSON.message) {
                message = xhr.responseJSON.message;
            }
            showReadStatusFailure(message);
            console.error("Failed to update read status", xhr);
        }).always(function() {
            readStatusWriteInFlight = false;
        });
    }

    var seriesNavigationModalId = "seriesNavigationModal";
    var seriesNavigationDialog = document.getElementById(seriesNavigationModalId);

    seriesNavigationDialog.addEventListener("click", function(event) {
        if (event.target === seriesNavigationDialog) {
            seriesNavigationDialog.close();
        }
    });

    document.getElementById("seriesNavigationClose").addEventListener("click", function() {
        seriesNavigationDialog.close();
    });

    function showSeriesNavigationModal() {
        $.ajax(calibre.seriesNavigationUrl, {
            method: "get",
            headers: { "X-CSRFToken": $("input[name='csrf_token']").val() },
        }).done(function(data) {
            var nextLink = $("#seriesNavigationNext");
            var returnLink = $("#seriesNavigationReturn");

            if (data && data.next_book) {
                nextLink.attr("href", data.next_book.url).removeClass("hidden").show();
            } else {
                nextLink.removeAttr("href").addClass("hidden").hide();
            }
            if (data && data.series_url) {
                returnLink.attr("href", data.series_url);
            } else {
                returnLink.attr("href", "/");
            }

            if (!seriesNavigationDialog.open) {
                seriesNavigationDialog.showModal();
            }
        }).fail(function() {
            $("#seriesNavigationNext").removeAttr("href").hide();
            $("#seriesNavigationReturn").attr("href", "/");
            if (!seriesNavigationDialog.open) {
                seriesNavigationDialog.showModal();
            }
        });
    }

    function completeExplicitNavigation() {
        if (!explicitNavigationPending) {
            return;
        }
        explicitNavigationPending = false;
        explicitNavigationStartLocation = null;
        setFinishedStatus();
        showSeriesNavigationModal();
    }

    Object.keys(themes).forEach(function (theme) {
        reader.rendition.themes.register(theme, themes[theme].css_path);
    });

    if (calibre.useBookmarks) {
        reader.on("reader:bookmarked", updateBookmark.bind(reader, "add"));
        reader.on("reader:unbookmarked", updateBookmark.bind(reader, "remove"));
    } else {
        $("#bookmark, #show-Bookmarks").remove();
    }

    // Enable swipe support
    // I have no idea why swiperRight/swiperLeft from plugins is not working, events just don't get fired
    var touchStart = 0;
    var touchEnd = 0;

    reader.rendition.on('touchstart', function(event) {
        touchStart = event.changedTouches[0].screenX;
    });
    reader.rendition.on('touchend', function(event) {
      touchEnd = event.changedTouches[0].screenX;
        if (touchStart < touchEnd) {
            if(reader.book.package.metadata.direction === "rtl") {
    			reader.rendition.next();
    		} else {
    			reader.rendition.prev();
    		}
            // Swiped Right
        }
        if (touchStart > touchEnd) {
            if(reader.book.package.metadata.direction === "rtl") {
    			reader.rendition.prev();
    		} else {
                reader.rendition.next();
    		}
            // Swiped Left
        }
    });

    // Update progress percentage
    let progressDiv = document.getElementById("progress");
    // Pages counter (virtual pages via EPUB locations)
    let pagesDiv = document.getElementById("pages-count");
    // Honor saved visibility preference for pages counter
    (function () {
        try {
            var pref = localStorage.getItem("calibre.reader.showPages");
            var show = pref === null ? true : pref === "true";
            if (pagesDiv)
                pagesDiv.style.visibility = show ? "visible" : "hidden";
        } catch (e) {}
    })();

    reader.book.ready.then(() => {
        let locations_key = reader.book.key() + "-locations";
        // Key to persist last-read position for this book in localStorage
        let position_key = "calibre.reader.position." + reader.book.key();
        let stored_locations = localStorage.getItem(locations_key);
        reader.rendition.on("relocated", (location) => {
            if (!readerInitialized) {
                readerInitialized = true;
                explicitNavigationPending = false;
                explicitNavigationAttempted = false;
            }

            let percentage = getReaderProgress(location, reader);
            progressDiv.textContent = percentage + "%";

            if (shouldShowSeriesNavigation(percentage, explicitNavigationPending)) {
                completeExplicitNavigation();
            } else if (percentage < 100) {
                if (!explicitNavigationPending ||
                    getLocationIdentity(location) !== explicitNavigationStartLocation) {
                    explicitNavigationPending = false;
                    explicitNavigationStartLocation = null;
                    explicitNavigationAttempted = false;
                }
            }

            // Pages based on generated EPUB locations (CFI positions)
            const pageCounter = getReaderPageCounter(location, reader);
            if (pageCounter) {
                pagesDiv.textContent = pageCounter;
                pagesDiv.style.visibility = "visible";
            } else {
                pagesDiv.textContent = "";
                pagesDiv.style.visibility = "hidden";
            }

            // Persist last position (CFI + percentage) to localStorage so reader can restore on next open
            try {
                var posObj = {
                    cfi: location.start.cfi,
                    percentage: location.start.percentage,
                };
                localStorage.setItem(
                    position_key,
                    JSON.stringify(posObj)
                );
            } catch (e) {}
        });

        // Restore position and attach progress handling before generating locations.
        try {
            var savedPosition = localStorage.getItem(position_key);
            if (savedPosition) {
                var savedPositionObject = JSON.parse(savedPosition);
                if (savedPositionObject && savedPositionObject.cfi) {
                    reader.rendition.display(savedPositionObject.cfi);
                }
            }
        } catch (e) {}

        reader.rendition.reportLocation();
        progressDiv.style.visibility = "visible";

        if (stored_locations) {
            reader.book.locations.load(stored_locations);
        } else {
            reader.book.locations.generate().then(() => {
                localStorage.setItem(locations_key, reader.book.locations.save());
            });
        }
    });

    /**
     * @param {string} action - Add or remove bookmark
     * @param {string|int} location - Location or zero
     */
    function updateBookmark(action, location) {
        // Remove other bookmarks (there can only be one)
        if (action === "add") {
            this.settings.bookmarks
                .filter(function (bookmark) {
                    return bookmark && bookmark !== location;
                })
                .map(
                    function (bookmark) {
                        this.removeBookmark(bookmark);
                    }.bind(this)
                );
        }

        var csrftoken = $("input[name='csrf_token']").val();

        // Save to database
        $.ajax(calibre.bookmarkUrl, {
            method: "post",
            data: { bookmark: location || "" },
            headers: { "X-CSRFToken": csrftoken },
        }).fail(function (xhr, status, error) {
            alert(error);
        });
    }

    // Default settings load
    const theme = localStorage.getItem("calibre.reader.theme") ?? "lightTheme";
    selectTheme(theme);

    // Restore saved font and font size after reader is ready
    reader.book.ready.then(() => {
        const savedFontSize = localStorage.getItem("calibre.reader.fontSize");
        if (savedFontSize) {
            reader.rendition.themes.fontSize(`${savedFontSize}%`);
        }

        const savedFont = localStorage.getItem("calibre.reader.font");
        if (savedFont && window.selectFont) {
            window.selectFont(savedFont);
        }
    });
})();

if (typeof module === "object" && module.exports) {
    module.exports = {
        getReaderProgress: getReaderProgress,
        getReaderPageCounter: getReaderPageCounter,
        getNextSeriesBook: getNextSeriesBook,
        getPreferredReaderFormat: getPreferredReaderFormat,
        shouldShowSeriesNavigation: shouldShowSeriesNavigation,
    };
}
