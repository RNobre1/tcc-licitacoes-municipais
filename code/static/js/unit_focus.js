// Moves the focus to the unit block when the server has just put it on the page, so a keyboard
// user lands on the warning or on the form that opened, not on the price above it.
document.addEventListener("htmx:afterSettle", function () {
  var block = document.querySelector("[data-unit-focus]:not([data-focused])");
  if (!block) return;
  block.setAttribute("data-focused", "");
  block.focus();
});
