(function () {
    function syncWarning(field) {
        var limit = Number.parseInt(field.dataset.longDescriptionLimit || "", 10);
        var message = field.dataset.longDescriptionMessage || "";
        if (!Number.isFinite(limit) || limit <= 0 || !message) {
            return;
        }
        var container = field.closest(".form-field");
        if (!container) {
            return;
        }
        var existing = container.querySelector("[data-long-description-warning]");
        var isLong = field.value.trim().length > limit;

        if (isLong) {
            if (!existing) {
                var warning = document.createElement("p");
                warning.className = "notice notice-warning field-warning";
                warning.setAttribute("data-long-description-warning", "");
                var small = document.createElement("small");
                small.textContent = message;
                warning.appendChild(small);
                field.insertAdjacentElement("afterend", warning);
            }
        } else if (existing) {
            existing.remove();
        }
    }

    document.addEventListener("input", function (event) {
        var target = event.target;
        if (target && target.matches && target.matches("[data-long-description-limit]")) {
            syncWarning(target);
        }
    });
})();
