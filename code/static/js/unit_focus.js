// Moves the focus after a unit action, once: to the "Desfazer" of a price just confirmed, and to
// the warning block of a price whose confirmation was undone, or whose form has just opened.
document.addEventListener("htmx:afterSettle", function () {
  var kept = document.querySelector("[data-focus-on-settle]");
  if (kept) {
    kept.removeAttribute("data-focus-on-settle");
    kept.focus();
    return;
  }
  var block = document.querySelector("[data-unit-focus]:not([data-focused])");
  if (!block) return;
  block.setAttribute("data-focused", "");
  block.focus();
});
