/* The band keeps the item in view while the list scrolls, and its height follows the length of the
   specification. The stylesheet reads it to place the calculation column and the scroll margin. */
(function () {
    var header = document.querySelector(".site-header");
    var navigation = header.querySelector("nav");

    function publish() {
        var visible = header.offsetHeight - navigation.offsetHeight;
        document.documentElement.style.setProperty("--band-height", visible + "px");
    }

    new ResizeObserver(publish).observe(header);
    publish();
})();
