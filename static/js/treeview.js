// The sums behind the view of the tree: where it opens and how far it zooms.
// They are apart from tree.js so that the tests can run them without a browser.
//
// A view is {x, y, scale}: the point of the drawing in the middle of the
// screen, and how many screen pixels each unit of the drawing takes. So
// "font size x scale" is the real height of the letters on the screen.
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.RaizesTreeView = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  var READABLE = 14; // pixels: the name of the person the tree opens on
  var SMALLEST = 12; // pixels: no name is smaller than this when it opens on a person
  var LARGEST = 28; // pixels: every name reaches this at the maximum zoom
  var NARROW = 700; // pixels: up to this width (phones) the tree opens on a person
  var SHORT = 500; // pixels: the same up to this window height (phones on their side)
  var BEYOND = 0.6; // zooming out stops at this share of the whole-family scale

  function fonts(people) {
    return people.map(function (person) {
      return person.font;
    });
  }

  // The scales allowed, and the one that shows the whole family.
  function limits(whole, size, people) {
    var max = LARGEST / Math.min.apply(null, fonts(people));
    // A family of one or two people must not become gigantic.
    var fit = Math.min(size.width / whole.width, size.height / whole.height, max);
    return {
      // The readable size is always allowed, even if the whole family is larger.
      min: Math.min(fit * BEYOND, READABLE / Math.max.apply(null, fonts(people))),
      whole: fit,
      max: max,
    };
  }

  function wholeFamily(whole, size, people) {
    return {
      x: whole.x + whole.width / 2,
      y: whole.y + whole.height / 2,
      scale: limits(whole, size, people).whole,
    };
  }

  function focusOn(person) {
    return { x: person.x, y: person.y, scale: READABLE / person.font };
  }

  // The person asked for, or the central one, or the one nearest to the middle
  // of the drawing (so that the tree never opens on an empty area).
  function startPerson(people, whole, wanted) {
    function find(test) {
      return people.filter(test)[0];
    }
    function fromMiddle(person) {
      return Math.hypot(person.x - whole.x - whole.width / 2, person.y - whole.y - whole.height / 2);
    }
    return (
      find(function (person) { return person.id === wanted; }) ||
      find(function (person) { return person.central; }) ||
      people.reduce(function (best, person) {
        return fromMiddle(person) < fromMiddle(best) ? person : best;
      })
    );
  }

  // Computers open on the whole family. Phones too, but only if every name can
  // be read; otherwise they open on one person.
  function opensWhole(whole, size, people, windowHeight) {
    var smallest = Math.min.apply(null, fonts(people)) * limits(whole, size, people).whole;
    return (size.width > NARROW && windowHeight > SHORT) || smallest >= SMALLEST;
  }

  // Zoom keeping the given point of the drawing under the same screen point.
  function zoomed(view, point, factor, allowed) {
    var scale = Math.max(allowed.min, Math.min(allowed.max, view.scale * factor));
    var ratio = view.scale / scale;
    return {
      x: point.x - (point.x - view.x) * ratio,
      y: point.y - (point.y - view.y) * ratio,
      scale: scale,
    };
  }

  // The viewBox has the proportions of the element, not of the family: the
  // browser then adds no margins and the scale above is the real one.
  function viewBox(view, size) {
    var width = size.width / view.scale;
    var height = size.height / view.scale;
    return [view.x - width / 2, view.y - height / 2, width, height].join(" ");
  }

  return {
    limits: limits,
    wholeFamily: wholeFamily,
    focusOn: focusOn,
    startPerson: startPerson,
    opensWhole: opensWhole,
    zoomed: zoomed,
    viewBox: viewBox,
  };
});
