/* A click that gets no answer changes nothing on the page, so say it. The notice stays until the page
   is reloaded: a later click that works says nothing about the one that failed. An expired session
   (401) is already on its way to the login page. */
(function () {
    var notice = document.getElementById("action-failed");

    ["htmx:responseError", "htmx:sendError", "htmx:timeout"].forEach(function (failure) {
        document.addEventListener(failure, function (event) {
            if (event.detail.xhr.status !== 401) {
                notice.hidden = false;
            }
        });
    });
})();
