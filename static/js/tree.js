// The family tree page.
//
// The drawing is made on the server (Python). This script:
// - moves and zooms it (drag, Ctrl + mouse wheel, two fingers, buttons, keys);
// - opens it in full screen, where one finger and the plain wheel also work;
// - opens on the whole family (computers) or on the central person, with a
//   readable name (phones), or on the person that the address asks for
//   (tree/?person=<identifier>). The sums are in treeview.js.
(function () {
  "use strict";

  var svg = document.getElementById("family-tree");
  if (!svg) {
    return;
  }
  var frame = document.getElementById("tree-frame");
  var hint = document.getElementById("tree-hint");
  var View = window.RaizesTreeView;
  var strings = JSON.parse(document.getElementById("tree-strings").textContent);

  var DRAG_THRESHOLD = 5; // pixels before a press becomes a drag

  var full = svg.viewBox.baseVal;
  var whole = { x: full.x, y: full.y, width: full.width, height: full.height };
  var people = Array.prototype.map.call(svg.querySelectorAll("a.person"), function (link) {
    var dot = link.querySelector("circle.dot");
    return {
      id: link.getAttribute("data-id"),
      central: link.classList.contains("central"),
      x: parseFloat(dot.getAttribute("cx")),
      y: parseFloat(dot.getAttribute("cy")),
      font: parseFloat(link.querySelector("text").getAttribute("font-size")),
    };
  });
  var wanted = new URLSearchParams(window.location.search).get("person");
  var start = View.startPerson(people, whole, wanted);

  var size; // of the drawing area, in screen pixels
  var limits; // of the zoom, for that size
  var view; // {x, y, scale}: see treeview.js
  // What a change of size does: "opening" opens again for the new size, "whole"
  // (the visitor asked for the whole family) fits it again, "own" keeps the
  // place that the visitor went to.
  var mode = "opening";
  var anchor = start; // "+" goes to this person, until the visitor moves the tree

  function measure() {
    var box = svg.getBoundingClientRect();
    size = { width: box.width, height: box.height };
    limits = View.limits(whole, size, people);
  }

  function apply() {
    svg.setAttribute("viewBox", View.viewBox(view, size));
  }

  function isFull() {
    return frame.classList.contains("is-full");
  }

  var hintTimer = null;
  function showHint(text) {
    hint.textContent = text;
    hint.classList.add("visible");
    clearTimeout(hintTimer);
    hintTimer = setTimeout(function () {
      hint.classList.remove("visible");
    }, 4500); // time to read it
  }

  // Convert a point of the screen to a point of the drawing.
  function toDrawing(clientX, clientY) {
    var matrix = svg.getScreenCTM();
    if (!matrix) {
      return { x: view.x, y: view.y };
    }
    var point = svg.createSVGPoint();
    point.x = clientX;
    point.y = clientY;
    return point.matrixTransform(matrix.inverse());
  }

  // Zoom keeping the given point of the drawing under the same screen point.
  function zoomAt(point, factor) {
    view = View.zoomed(view, point, factor, limits);
    mode = "own";
    apply();
  }

  function zoomWithButton(factor) {
    if (anchor && factor > 1) {
      view = { x: anchor.x, y: anchor.y, scale: view.scale };
    }
    zoomAt(view, factor);
  }

  function moveBy(x, y) {
    view.x += x;
    view.y += y;
    mode = "own";
    anchor = null;
    apply();
  }

  function fit() {
    view = View.wholeFamily(whole, size, people);
    anchor = start;
    apply();
  }

  function goToStart() {
    view = View.focusOn(start);
    anchor = start;
    apply();
  }

  // A computer opens on the whole family; a phone, on a person with a readable name.
  function open() {
    if (View.opensWhole(whole, size, people, window.innerHeight)) {
      fit();
    } else {
      goToStart();
    }
  }

  function fitAsked() {
    mode = "whole";
    fit();
  }

  function linkOf(person) {
    return svg.querySelector('a.person[data-id="' + person.id + '"]');
  }

  // Where the visible part of the page ends: on phones, at the bar of pages.
  function bottomEdge() {
    var bar = document.querySelector(".site-nav").getBoundingClientRect();
    return bar.top > window.innerHeight / 2 ? bar.top : window.innerHeight;
  }

  // On short screens the heading leaves little room: if the person the tree
  // opened on is below the edge, scroll the page just enough.
  function scrollToStart() {
    if (view.scale <= limits.whole || !anchor || isFull()) {
      return; // everybody is shown, or the visitor went somewhere else
    }
    if (linkOf(anchor).getBoundingClientRect().bottom > bottomEdge()) {
      frame.scrollIntoView({ block: "nearest" });
    }
  }

  // The drawing area has another size (phone turned, window resized).
  function resized() {
    measure();
    if (mode === "whole") {
      fit();
    } else if (mode === "opening") {
      open();
    } else {
      zoomAt(view, 1); // same place and same size of letters, within the new limits
    }
    scrollToStart();
  }

  // ----- Mouse wheel -----
  // The plain wheel scrolls the page (to reach the legend); Ctrl + wheel, a
  // trackpad pinch (which browsers send as Ctrl + wheel) or the full screen
  // zoom the tree.
  svg.addEventListener(
    "wheel",
    function (event) {
      if (!event.ctrlKey && !event.metaKey && !isFull()) {
        showHint(strings.wheelHint);
        return;
      }
      event.preventDefault();
      var factor = Math.pow(1.0015, -event.deltaY);
      anchor = null;
      zoomAt(toDrawing(event.clientX, event.clientY), factor);
    },
    { passive: false }
  );

  // ----- Dragging and pinching -----
  // Mouse and pen: drag to move. Touch: outside the full screen one finger
  // scrolls the page (the browser does it) and two fingers move and zoom;
  // in full screen one finger also moves the tree.
  var pointers = {}; // pointerId -> {x, y, type} on the screen
  var dragStart = null;
  var dragged = false;
  var pinch = null;

  function pointerList() {
    return Object.keys(pointers).map(function (id) {
      return pointers[id];
    });
  }

  function distance(a, b) {
    return Math.hypot(a.x - b.x, a.y - b.y);
  }

  function middle(list) {
    return { x: (list[0].x + list[1].x) / 2, y: (list[0].y + list[1].y) / 2 };
  }

  function panBy(fromX, fromY, toX, toY) {
    var before = toDrawing(fromX, fromY);
    var after = toDrawing(toX, toY);
    moveBy(before.x - after.x, before.y - after.y);
  }

  svg.addEventListener("pointerdown", function (event) {
    if (event.pointerType === "mouse" && event.button !== 0) {
      return;
    }
    pointers[event.pointerId] = { x: event.clientX, y: event.clientY, type: event.pointerType };
    var list = pointerList();
    if (list.length === 1) {
      dragStart = { x: event.clientX, y: event.clientY };
      dragged = false;
    } else if (list.length === 2) {
      pinch = { distance: distance(list[0], list[1]), middle: middle(list) };
      dragged = true;
    }
  });

  svg.addEventListener("pointermove", function (event) {
    var previous = pointers[event.pointerId];
    if (!previous) {
      return;
    }
    var list = pointerList();
    var oneFingerMoves = event.pointerType !== "touch" || isFull();

    if (list.length === 1 && oneFingerMoves) {
      if (!dragged && distance(dragStart, { x: event.clientX, y: event.clientY }) < DRAG_THRESHOLD) {
        return;
      }
      if (!dragged) {
        dragged = true;
        svg.classList.add("dragging");
        try {
          svg.setPointerCapture(event.pointerId);
        } catch (error) {
          // Some browsers refuse; dragging still works.
        }
      }
      panBy(previous.x, previous.y, event.clientX, event.clientY);
    }

    pointers[event.pointerId] = { x: event.clientX, y: event.clientY, type: event.pointerType };

    if (list.length === 2 && pinch) {
      list = pointerList();
      var now = { distance: distance(list[0], list[1]), middle: middle(list) };
      panBy(pinch.middle.x, pinch.middle.y, now.middle.x, now.middle.y);
      if (pinch.distance > 0 && now.distance > 0) {
        zoomAt(toDrawing(now.middle.x, now.middle.y), now.distance / pinch.distance);
      }
      pinch = now;
    }
  });

  function release(event) {
    var wasTouch = pointers[event.pointerId] && pointers[event.pointerId].type === "touch";
    delete pointers[event.pointerId];
    if (pointerList().length < 2) {
      pinch = null;
    }
    if (pointerList().length === 0) {
      svg.classList.remove("dragging");
    }
    // The browser took a one-finger touch to scroll the page: explain how to move the tree.
    if (event.type === "pointercancel" && wasTouch && !isFull()) {
      showHint(strings.touchHint);
    }
  }

  svg.addEventListener("pointerup", release);
  svg.addEventListener("pointercancel", release);

  // A drag that ends on top of a person must not open that person's page.
  svg.addEventListener(
    "click",
    function (event) {
      if (dragged) {
        event.preventDefault();
        event.stopPropagation();
        dragged = false;
      }
    },
    true
  );

  // ----- Buttons and keyboard -----
  document.getElementById("tree-zoom-in").addEventListener("click", function () {
    zoomWithButton(1.4);
  });
  document.getElementById("tree-zoom-out").addEventListener("click", function () {
    zoomWithButton(1 / 1.4);
  });
  document.getElementById("tree-fit").addEventListener("click", fitAsked);

  var fullButton = document.getElementById("tree-full");
  function setFull(on) {
    frame.classList.toggle("is-full", on);
    document.body.classList.toggle("tree-is-full", on);
    fullButton.setAttribute("aria-pressed", on ? "true" : "false");
    fullButton.textContent = on ? strings.exitFullScreen : strings.fullScreen;
    if (on && mode === "whole") {
      mode = "opening"; // on a phone the whole family is just as tiny in full screen
    }
    resized();
  }
  fullButton.addEventListener("click", function () {
    setFull(!isFull());
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && isFull()) {
      setFull(false);
    }
  });

  svg.addEventListener("keydown", function (event) {
    var step = size.width / view.scale / 10;
    if (event.key === "+" || event.key === "=") {
      zoomWithButton(1.4);
    } else if (event.key === "-") {
      zoomWithButton(1 / 1.4);
    } else if (event.key === "0") {
      fitAsked();
    } else if (event.key === "ArrowLeft") {
      moveBy(-step, 0);
    } else if (event.key === "ArrowRight") {
      moveBy(step, 0);
    } else if (event.key === "ArrowUp") {
      moveBy(0, -step);
    } else if (event.key === "ArrowDown") {
      moveBy(0, step);
    } else {
      return;
    }
    event.preventDefault();
  });

  // ----- Going through the people with the Tab key -----
  // A person who gets the focus outside the view goes to the middle. Not with
  // a mouse or a finger: they are on the person already, and may be dragging.
  // Nor on coming back from another tab or window, when the browser gives the
  // focus again to the person who had it. Any key ends the pause.
  var ignoreFocus = false;
  function pauseFocus() {
    ignoreFocus = true;
  }
  document.addEventListener("pointerdown", pauseFocus, true);
  window.addEventListener("blur", pauseFocus);
  document.addEventListener("keydown", function () {
    ignoreFocus = false;
  }, true);
  svg.addEventListener("focusin", function (event) {
    var link = event.target.closest("a.person");
    if (!link || ignoreFocus) {
      return;
    }
    var person = people.filter(function (one) {
      return one.id === link.getAttribute("data-id");
    })[0];
    var area = svg.getBoundingClientRect();
    var box = link.getBoundingClientRect(); // the circle and the name
    if (box.left < area.left || box.right > area.right || box.top < area.top || box.bottom > area.bottom) {
      moveBy(person.x - view.x, person.y - view.y);
    }
    anchor = person; // "+" goes to them
    link.scrollIntoView({ block: "nearest" }); // the page too, to where they are now
  });

  // ----- Opening -----
  measure();
  if (wanted && start.id === wanted) {
    // "See in the tree" from a person's page: tree/?person=<identifier>
    mode = "own";
    goToStart();
    var link = linkOf(start);
    link.classList.add("focused");
    link.focus();
  } else {
    open();
    scrollToStart();
  }

  function whenSizeChanges() {
    var box = svg.getBoundingClientRect();
    if (box.width && (box.width !== size.width || box.height !== size.height)) {
      resized();
    }
  }
  if (window.ResizeObserver) {
    new ResizeObserver(whenSizeChanges).observe(svg);
  } else {
    window.addEventListener("resize", whenSizeChanges);
  }
})();
