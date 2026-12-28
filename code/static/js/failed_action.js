/* A click that gets no answer changes nothing on the page, so say it. The notice stays until the page
   is reloaded: a later click that works says nothing about the one that failed. An expired session
   (401) is already on its way to the login page. */
(function () {
    var notice = document.getElementById("action-failed");

    function show(event) {
        if (event.detail.xhr.status !== 401) {
            notice.hidden = false;
        }
    }

    /* On the sender itself: if another answer repaints it meanwhile, its events stop bubbling. */
    document.addEventListener("htmx:beforeSend", function (event) {
        ["htmx:responseError", "htmx:sendError", "htmx:timeout"].forEach(function (failure) {
            event.detail.elt.addEventListener(failure, show);
        });
    });
})();
