// Opens a photo in large size over the page, with its caption. The window is
// in _lightbox.html, with its texts already translated. Without this script the
// link still works: it opens the photo on its own.
(function () {
  "use strict";

  var dialog = document.getElementById("lightbox");
  if (!dialog || !dialog.showModal) {
    return; // old browser: the link opens the photo
  }

  // A click outside the photo closes it.
  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) {
      dialog.close();
    }
  });

  document.addEventListener("click", function (event) {
    var link = event.target.closest && event.target.closest("a.photo-link");
    if (!link) {
      return;
    }
    event.preventDefault();
    var caption = link.getAttribute("data-caption") || "";
    var image = dialog.querySelector("img");
    image.src = link.getAttribute("href");
    image.alt = caption;
    dialog.querySelector(".lightbox-caption").textContent = caption;
    dialog.showModal();
  });
})();
