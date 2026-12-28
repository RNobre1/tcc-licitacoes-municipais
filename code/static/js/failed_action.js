/* A decision that gets no answer must not look like one that worked: the click changes nothing on
   the page, so say it. An expired session (401) is already on its way to the login page. */
(function () {
    var notice = document.getElementById("action-failed");

    document.addEventListener("htmx:afterRequest", function (event) {
        notice.hidden = event.detail.successful === true || event.detail.xhr.status === 401;
    });
})();
