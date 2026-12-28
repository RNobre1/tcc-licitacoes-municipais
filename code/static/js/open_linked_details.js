/* Open a closed <details> when a link on the page, or the address itself, points to it. */
(function () {
    function openLinked(hash) {
        var target = hash.length > 1 ? document.getElementById(hash.slice(1)) : null;
        if (!target || target.tagName !== "DETAILS") {
            return;
        }
        target.open = true;
        var field = target.querySelector("input:not([type=hidden]), textarea, select");
        if (field) {
            /* Following the link resets the focus, so the field takes it afterwards. */
            window.setTimeout(function () {
                field.focus();
            }, 0);
        }
    }

    document.addEventListener("click", function (event) {
        var link = event.target.closest('a[href^="#"]');
        if (link) {
            openLinked(link.hash);
        }
    });
    openLinked(window.location.hash);
})();
