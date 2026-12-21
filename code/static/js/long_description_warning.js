(function () {
    function buildWarningMessage(limit) {
        return (
            "Descrição longa (acima de " +
            limit +
            " caracteres): o envio continua permitido, mas textos muito longos podem dificultar a busca."
        );
    }

    function syncWarning(field) {
        var limit = Number.parseInt(field.dataset.longDescriptionLimit || "", 10);
        if (!Number.isFinite(limit) || limit <= 0) {
            return;
        }
        var container = field.closest(".form-field") || field.closest("form");
        if (!container) {
            return;
        }
        var existing = container.querySelector("[data-long-description-warning]");
        var isLong = field.value.trim().length > limit;

        if (isLong) {
            if (!existing) {
                var warning = document.createElement("p");
                warning.className = field.closest(".form-field")
                    ? "notice notice-warning field-warning"
                    : "notice notice-warning";
                warning.setAttribute("data-long-description-warning", "");
                var small = document.createElement("small");
                small.textContent = buildWarningMessage(limit);
                warning.appendChild(small);
                var anchor =
                    container.querySelector(".query-reset-link") ||
                    field.closest(".input-row") ||
                    field;
                anchor.insertAdjacentElement("afterend", warning);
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
