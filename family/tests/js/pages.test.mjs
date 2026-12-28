// Tests of the strip of photos, the search page and the enlarged photo: the
// real carousel.js, search.js and gallery.js, run on a small imitation of the
// page (only what the scripts use). Run with:
//   node --test family/tests/js/
// The Python tests run them too.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { test } from "node:test";
import vm from "node:vm";

const require = createRequire(import.meta.url);
const Carousel = require("../../../static/js/carousel.js");
const Search = require("../../../static/js/search.js");
const GALLERY = readFileSync(new URL("../../../static/js/gallery.js", import.meta.url), "utf-8");

const ROUND = 1000; // pixels: the width of one row of photos

function element(attributes = {}) {
  const classes = new Set();
  const listeners = {};
  const style = {};
  const self = {
    hidden: true,
    value: "",
    offsetWidth: ROUND,
    clientWidth: 360,
    style: { setProperty: (name, value) => (style[name] = value), get: (name) => style[name] },
    classList: {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
    },
    getAttribute: (name) => attributes[name] ?? null,
    setAttribute: (name, value) => (attributes[name] = value),
    addEventListener: (type, listener) => (listeners[type] ||= []).push(listener),
    fire: (type, event = {}) => (listeners[type] || []).forEach((listener) => listener(event)),
    querySelectorAll: () => [],
    cloneNode: () => element(),
    appendChild() {},
    insertBefore() {},
    insertAdjacentHTML() {},
    closest: () => self,
  };
  return self;
}

function openStrip({ photos = 5, reduce = false } = {}) {
  const [section, viewport, track] = [element(), element(), element()];
  section.querySelector = (selector) => (selector === ".carousel-track" ? track : viewport);
  const button = element({ "data-pause": "Pause", "data-play": "Play" });
  const doc = Object.assign(element(), {
    documentElement: element({ "data-root": "/" }),
    getElementById: (id) => ({ carousel: section, "carousel-pause": button })[id],
    createElement: () => element(),
  });
  const win = {
    matchMedia: () => ({ matches: reduce }),
    addEventListener() {},
    getComputedStyle: () => ({ transform: -1200 }), // where the animation has the strip now
    DOMMatrix: function (transform) { this.m41 = transform; },
  };
  const list = Array.from({ length: photos }, (_, id) => ({ id, thumb: "t.jpg", large: "l.jpg", caption: "" }));
  Carousel.start(doc, win, { photos: list });
  const finger = (type, x, pointerType = "touch") => viewport.fire(type, { clientX: x, pointerType, isPrimary: true });
  return { section, track, button, finger };
}

test("the finger slides the strip, which then goes on from there", () => {
  const { track, finger } = openStrip();
  finger("pointerdown", 300);
  finger("pointermove", 290); // from here on it is not a tap
  finger("pointermove", 190);

  assert.equal(track.classList.contains("is-steered"), true);
  assert.equal(track.style.get("--steer"), "-1300px"); // 100 more than the 1200 it had

  finger("pointerup", 190);
  assert.equal(track.classList.contains("is-steered"), false);
  assert.equal(track.classList.contains("is-moving"), true);
  const seconds = Carousel.duration(ROUND);
  assert.equal(track.style.get("--carousel-delay"), `${-(seconds * 300) / ROUND}s`);
});

test("a tap, a mouse or reduced motion do not slide the strip", () => {
  for (const [options, to, pointer] of [[{}, 297, "touch"], [{}, 100, "mouse"], [{ reduce: true }, 100, "touch"]]) {
    const { track, finger } = openStrip(options);
    finger("pointerdown", 300, pointer);
    finger("pointermove", to, pointer);
    finger("pointermove", to - 1, pointer);
    assert.equal(track.classList.contains("is-steered"), false);
  }
});

test("the pause button shows and works only when the strip moves", () => {
  const { section, button } = openStrip();
  assert.equal(button.hidden, false);
  button.fire("click");
  assert.equal(section.classList.contains("is-paused"), true);

  assert.equal(openStrip({ photos: 3 }).button.hidden, true);
  assert.equal(openStrip({ reduce: true }).button.hidden, true);
});

// A screen that answers the two questions search.js may ask about its size.
function openSearch({ width, height }) {
  const fields = "text from to born lived distance generation status occupation tag photos interview recipe".split(" ");
  const filters = { open: true };
  const form = Object.assign(element(), {
    elements: Object.fromEntries(fields.map((name) => [name, element()])),
    querySelector: () => filters,
  });
  const parts = { "search-form": form, "search-results": element(), "active-filters": element() };
  parts["search-strings"] = { textContent: JSON.stringify({ results: { one: "", other: "" }, activeFilters: { one: "%(count)s filter", other: "%(count)s filters" } }) };
  const matchMedia = (query) => ({
    matches: query.split(",").some((part) => {
      const [, side, size, unit] = /max-(width|height): (\d+)(rem|px)/.exec(part);
      return (side === "width" ? width : height) <= size * (unit === "rem" ? 16 : 1);
    }),
  });
  const doc = {
    documentElement: element({ "data-root": "/", "data-lang": "es" }),
    defaultView: { location: { search: "" }, matchMedia },
    getElementById: (id) => parts[id],
  };
  Search.start(doc, { central: null, people: [], places: {}, recipes: [], unions: [] });
  return { form, filters, active: parts["active-filters"] };
}

test("the filters are folded on phones, upright or on their side, and open on computers", () => {
  assert.equal(openSearch({ width: 360, height: 740 }).filters.open, false);
  assert.equal(openSearch({ width: 844, height: 390 }).filters.open, false);
  assert.equal(openSearch({ width: 1280, height: 800 }).filters.open, true);
});

test("the fold says how many filters are in use", () => {
  const { form, active } = openSearch({ width: 360, height: 740 });
  assert.equal(active.textContent, "");
  form.elements.born.value = "recife";
  form.elements.photos.checked = true;
  form.fire("change");
  assert.equal(active.textContent, "2 filters");
});

// Presses a link to a photo; says if the browser would still follow the link.
function pressPhoto({ dialog, isPhoto = true }) {
  const link = element({ href: "large.jpg", "data-caption": "Beach" });
  const doc = Object.assign(element(), { getElementById: () => dialog });
  vm.runInNewContext(GALLERY, { document: doc });
  let followed = true;
  const target = { closest: () => (isPhoto ? link : null) };
  doc.fire("click", { target, preventDefault: () => (followed = false) });
  return followed;
}

test("a photo opens over the page instead of leaving it", () => {
  const parts = { img: {}, ".lightbox-caption": {} };
  const dialog = Object.assign(element(), { open: false, querySelector: (selector) => parts[selector] });
  dialog.showModal = () => (dialog.open = true);

  assert.equal(pressPhoto({ dialog }), false);
  assert.equal(dialog.open, true);
  assert.deepEqual(parts, { img: { src: "large.jpg", alt: "Beach" }, ".lightbox-caption": { textContent: "Beach" } });
});

test("other links, and old browsers without this kind of window, follow the link", () => {
  assert.equal(pressPhoto({ dialog: Object.assign(element(), { showModal() {} }), isPhoto: false }), true);
  assert.equal(pressPhoto({ dialog: element() }), true);
});
