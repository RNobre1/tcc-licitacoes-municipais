(function () {
    "use strict";

    // The filters "awarded_only" and "place" search again as soon as they change.
    document.querySelectorAll("[data-submit-on-change]").forEach(function (field) {
        field.addEventListener("change", function () {
            if (typeof field.form.requestSubmit === "function") {
                field.form.requestSubmit();
            } else {
                field.form.submit();
            }
        });
    });
})();
