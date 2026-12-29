(function () {
    "use strict";

    var checkbox = document.getElementById("awarded_only");
    if (!checkbox || !checkbox.form) {
        return;
    }

    checkbox.addEventListener("change", function () {
        if (typeof checkbox.form.requestSubmit === "function") {
            checkbox.form.requestSubmit();
        } else {
            checkbox.form.submit();
        }
    });
})();
