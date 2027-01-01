/* The header of the price screening: the title can be hidden (kept in this browser), the
   description opens under the strip, and the words of the search wrap in a textarea.

   It is loaded in the head, so the class that hides the title is set before the first paint.
   Without JavaScript the page shows the title and the description, and the buttons are hidden. */
(function () {
    "use strict";

    var root = document.documentElement;
    var KEY = "screening-title-hidden";
    var NEWLINES = /\s*[\r\n]+\s*/g;

    function remembered() {
        try {
            return window.localStorage.getItem(KEY) === "1";
        } catch (error) {
            return false;
        }
    }

    function remember(hidden) {
        try {
            if (hidden) {
                window.localStorage.setItem(KEY, "1");
            } else {
                window.localStorage.removeItem(KEY);
            }
        } catch (error) {
            // Without storage the choice lasts for this page only.
        }
    }

    root.classList.add("js");
    if (remembered()) {
        root.classList.add("title-hidden");
    }

    // Between two lines and four: it grows as the person types, and goes back when they delete.
    function fitWords(field) {
        var style = window.getComputedStyle(field);
        var lineHeight = parseFloat(style.lineHeight) || parseFloat(style.fontSize) * 1.3;
        var padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
        var border = parseFloat(style.borderTopWidth) + parseFloat(style.borderBottomWidth);
        field.style.height = "auto";
        var wanted = field.scrollHeight + border;
        var least = lineHeight * 2 + padding + border;
        var most = lineHeight * 4 + padding + border;
        field.style.height = Math.min(Math.max(wanted, least), most) + "px";
    }

    function setUpHeader() {
        var description = document.getElementById("band-description");
        var openButton = document.querySelector("[data-description-toggle]");
        var titleButton = document.querySelector("[data-title-toggle]");
        var form = document.querySelector("[data-band-form]");
        var query = document.querySelector("[data-query]");

        if (description && openButton) {
            openButton.addEventListener("click", function () {
                var open = !description.classList.contains("is-open");
                description.classList.toggle("is-open", open);
                openButton.setAttribute("aria-expanded", String(open));
            });
        }

        if (titleButton) {
            titleButton.setAttribute(
                "aria-expanded",
                String(!root.classList.contains("title-hidden"))
            );
            titleButton.addEventListener("click", function () {
                var hide = !root.classList.contains("title-hidden");
                root.classList.toggle("title-hidden", hide);
                remember(hide);
                titleButton.setAttribute("aria-expanded", String(!hide));
                if (hide && description && openButton) {
                    // The description goes with the title; it opens again only on request.
                    description.classList.remove("is-open");
                    openButton.setAttribute("aria-expanded", "false");
                }
            });
        }

        if (form && query) {
            fitWords(query);
            query.addEventListener("input", function () {
                fitWords(query);
            });
            query.addEventListener("keydown", function (event) {
                // Enter searches; Shift+Enter keeps the browser's line break.
                if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
                    event.preventDefault();
                    form.requestSubmit();
                }
            });
            query.addEventListener("paste", function (event) {
                var pasted = event.clipboardData ? event.clipboardData.getData("text") : "";
                if (!/[\r\n]/.test(pasted)) {
                    return;
                }
                event.preventDefault();
                query.setRangeText(
                    pasted.replace(NEWLINES, " "),
                    query.selectionStart,
                    query.selectionEnd,
                    "end"
                );
                query.dispatchEvent(new Event("input", { bubbles: true }));
            });
            form.addEventListener("submit", function () {
                query.value = query.value.replace(NEWLINES, " ");
            });
        }
    }

    document.addEventListener("DOMContentLoaded", setUpHeader);
})();
