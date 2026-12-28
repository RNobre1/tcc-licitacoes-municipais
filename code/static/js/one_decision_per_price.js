/* One click per price until its answer arrives. The list sends its decisions one at a time, and HTMX
   stops the whole line, with no error, at a waiting button that an earlier answer already removed:
   every decision behind a repeated click would be lost. */
(function () {
    var WAITING = "is-waiting";

    document.addEventListener("click", function (event) {
        var button = event.target.closest("button[name=decision]");
        if (!button) {
            return;
        }
        var form = button.form;
        if (form.classList.contains(WAITING)) {
            event.preventDefault();
            event.stopImmediatePropagation();
            return;
        }
        form.classList.add(WAITING);
        button.addEventListener("htmx:afterRequest", function () {
            form.classList.remove(WAITING);
        }, { once: true });
    }, true);
})();
