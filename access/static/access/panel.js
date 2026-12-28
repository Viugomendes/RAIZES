// Every panel page (access/templates/admin/base_site.html): touching the link or a
// message of an invitation selects all of it, "Copy message" copies it, and two
// fields that Django leaves without a label of their own get a name.
// - The search box that the autocomplete adds to a multiple choice ("Lived in").
// - A file field ("Main photo"), which Django puts in a fieldset with a legend.
(function () {
  "use strict";

  function fieldName(text) {
    return text.replace(/:\s*$/, "").trim();
  }

  function nameFields() {
    document.querySelectorAll("select.admin-autocomplete[multiple]").forEach(function (select) {
      var label = document.querySelector('label[for="' + select.id + '"]');
      var box = select.parentNode.querySelector(".select2-search__field");
      if (label && box) {
        box.setAttribute("aria-label", fieldName(label.textContent));
      }
    });
    document.querySelectorAll('fieldset input[type="file"]').forEach(function (input) {
      var legend = input.closest("fieldset").querySelector("legend");
      if (legend && !input.labels.length && !input.hasAttribute("aria-label")) {
        input.setAttribute("aria-label", fieldName(legend.textContent));
      }
    });
  }

  // Django starts the autocomplete in a jQuery "ready" handler: ours runs after it.
  if (window.django && window.django.jQuery) {
    window.django.jQuery(nameFields);
  } else {
    nameFields();
  }
  // "Copy message" starts hidden: without this script it could do nothing.
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.hidden = false;
  });

  function copy(button) {
    var box = document.getElementById(button.dataset.copy);
    var status = button.closest("section").querySelector("[role=status]");
    // Browsers only allow copying on https or on this computer itself.
    function selectIt() {
      box.focus();
      box.select();
      status.textContent = button.dataset.selectIt;
    }
    if (!navigator.clipboard) {
      selectIt();
      return;
    }
    navigator.clipboard.writeText(box.value).then(function () {
      status.textContent = button.dataset.copied;
    }, selectIt);
  }

  document.addEventListener("click", function (event) {
    if (event.target.matches("[data-select-all]")) {
      event.target.select();
    } else if (event.target.matches("[data-copy]")) {
      copy(event.target);
    }
  });
  document.addEventListener("formset:added", function () {
    window.setTimeout(nameFields, 0);
  });
})();
