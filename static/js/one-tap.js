// A second tap on the button while the first one is still travelling would cancel
// its answer, and an invitation works only once: the second tap does nothing.
(function () {
  "use strict";

  document.querySelectorAll("form[data-one-tap]").forEach(function (form) {
    var sent = false;
    form.addEventListener("submit", function (event) {
      if (sent) {
        event.preventDefault();
      }
      sent = true;
    });
    // Back on this page from the browser's memory: the button works again.
    window.addEventListener("pageshow", function () {
      sent = false;
    });
  });
})();
