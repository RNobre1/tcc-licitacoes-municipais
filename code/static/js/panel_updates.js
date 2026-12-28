/* Every decision repaints the calculation panel. Two answers can arrive out of order, and the panel
   can hold text that was not saved yet: keep the newest data and what the person typed. */
(function () {
    var PANEL = "estimate-panel";
    var latest = 0;
    var stale = false;
    var draft = null;

    function isTyped(field) {
        return field.type === "radio"
            ? field.checked && !field.defaultChecked
            : field.value !== field.defaultValue;
    }

    /* The form that was sent follows the server; the others keep their state. */
    function keepDraft(sentForm) {
        var panel = document.getElementById(PANEL);
        var sections = Array.from(panel.querySelectorAll("details")).filter(function (section) {
            return !section.contains(sentForm);
        });
        var fields = Array.from(
            panel.querySelectorAll("textarea, input[type=text], input[type=radio]")
        ).filter(function (field) {
            return field.form !== sentForm && isTyped(field);
        });
        return { panel: panel, sections: sections, fields: fields };
    }

    function restoreDraft(panel) {
        draft.sections.forEach(function (section) {
            var current = panel.querySelector("details." + section.className);
            if (current) {
                current.open = section.open;
            }
        });
        draft.fields.forEach(function (field) {
            if (field.type === "radio") {
                panel.querySelectorAll("input[type=radio]").forEach(function (option) {
                    if (option.name === field.name && option.value === field.value) {
                        option.checked = true;
                    }
                });
                return;
            }
            var current = document.getElementById(field.id);
            if (current) {
                current.value = field.value;
            }
        });
    }

    document.addEventListener("htmx:beforeSwap", function (event) {
        var readAt = Number(event.detail.xhr.getResponseHeader("X-Read-At"));
        stale = readAt < latest;
        latest = Math.max(latest, readAt);
        draft = keepDraft(event.detail.elt);
    });

    document.addEventListener("htmx:oobBeforeSwap", function (event) {
        if (stale) {
            event.detail.shouldSwap = false;
        }
    });

    document.addEventListener("htmx:oobAfterSwap", function () {
        var panel = document.getElementById(PANEL);
        if (draft && panel !== draft.panel) {
            restoreDraft(panel);
            draft = null;
        }
    });
})();
