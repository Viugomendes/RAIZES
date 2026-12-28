// Tests of the family map: the real places.js and map.js, run on a small
// imitation of the page and of Leaflet (only what the scripts use). Run with:
//   node --test family/tests/js/
// The Python tests run them too.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const script = (name) => readFileSync(new URL(`../../../static/js/${name}`, import.meta.url), "utf-8");
const SCRIPTS = ["common.js", "kinship.js", "places.js", "map.js"].map(script);

const STRINGS = {
  allGenerations: "All",
  generations: {},
  generationOther: "Generation %(number)s",
  roles: { birth: "born", lives: "lives" },
  people: { one: "%(count)s person", other: "%(count)s people" },
  noPlaces: "No places",
};
const person = (id, name, birthPlace) => ({ id, name, birthPlace, livedIn: [], livesIn: null, deathPlace: null, restingPlace: null });
const FAMILY = {
  central: "ana",
  people: [person("ana", "Ana <Ruiz>", "recife"), person("rui", "Rui", "santos"), person("leo", "Leo", "farm")],
  unions: [{ id: 1, partners: ["rui"], children: [["ana", "biological"]] }],
  places: {
    santos: { name: "Santos", lat: -23, lon: -46 },
    recife: { name: "Recife", lat: -8, lon: -34 },
    farm: { name: "Farm", lat: null, lon: null }, // nobody knows where it was
  },
};

function element() {
  const listeners = {};
  return {
    dataset: { zoomIn: "Aproximar", zoomOut: "Afastar", hintTouch: "Two fingers" },
    classList: { add() {}, remove() {}, toggle() {} },
    setAttribute() {},
    getAttribute: () => "/",
    appendChild() {},
    addEventListener: (type, listener) => (listeners[type] = listener),
    fire: (type, event) => listeners[type](event),
    value: "",
    textContent: "",
    innerHTML: "",
  };
}

// Opens the page and returns what a visitor could see.
function openMap(data) {
  const parts = {};
  for (const id of ["family-map", "map-strings", "map-generation", "map-filters", "map-count", "map-places", "map-places-list"]) {
    parts[id] = element();
  }
  parts["map-strings"].textContent = JSON.stringify(STRINGS);
  const seen = { zoom: null, options: null, delays: [], markers: 0 };
  const chain = { addTo: () => chain, bindPopup: () => chain };
  const L = {
    Browser: { mobile: true },
    Control: { extend: () => function () { return chain; } },
    control: { zoom: (options) => { seen.zoom = options; return chain; } },
    tileLayer: () => chain,
    layerGroup: () => ({ addTo: () => ({ clearLayers: () => (seen.markers = 0) }) }),
    circleMarker: () => ({ bindPopup() {}, addTo: () => (seen.markers += 1) }),
    map: (_element, options) => {
      seen.options = options;
      return { dragging: { disable() {} }, fitBounds() {}, setView() {} };
    },
  };
  const window = {
    document: Object.assign(element(), {
      documentElement: { getAttribute: (name) => (name === "data-lang" ? "es" : "/") },
      getElementById: (id) => parts[id],
      createElement: element,
    }),
    location: { hash: "" },
    RAIZES_DATA: data,
    L,
    setTimeout: (_run, delay) => seen.delays.push(delay),
    clearTimeout() {},
  };
  window.window = window.self = window;
  vm.createContext(window);
  SCRIPTS.forEach((code) => vm.runInContext(code, window));
  return { parts, seen };
}

test("the zoom buttons have the names of the page, not the English ones of Leaflet", () => {
  const { seen } = openMap(FAMILY);

  assert.equal(seen.options.zoomControl, false);
  assert.deepEqual({ ...seen.zoom }, { zoomInTitle: "Aproximar", zoomOutTitle: "Afastar" });
});

test("the hint of the two fingers stays long enough to read it", () => {
  const { parts, seen } = openMap(FAMILY);
  parts["family-map"].fire("touchstart", { touches: [{}] });

  assert.equal(seen.delays.length, 1);
  assert.ok(seen.delays[0] >= 4000 && seen.delays[0] <= 5000);
});

test("the list has every place in order, with a link to each person", () => {
  const { parts } = openMap(FAMILY);
  const html = parts["map-places-list"].innerHTML;

  assert.deepEqual(html.match(/<strong>[^<]+/g), ["<strong>Farm", "<strong>Recife", "<strong>Santos"]);
  assert.match(html, /href="\/es\/people\/ana\/">Ana &lt;Ruiz&gt;<\/a>/);
  assert.match(html, /1 person/);
  assert.equal(parts["map-places"].hidden, false);
});

test("the list follows the generation", () => {
  const { parts, seen } = openMap(FAMILY);
  parts["map-generation"].value = "-1";
  parts["map-generation"].fire("change");

  assert.equal(seen.markers, 1);
  assert.match(parts["map-places-list"].innerHTML, /Santos/);
  assert.doesNotMatch(parts["map-places-list"].innerHTML, /Recife/);
});

test("without any place the notice shows and the list does not", () => {
  const { parts } = openMap({ ...FAMILY, places: {}, unions: [], people: [person("ana", "Ana", null)] });

  assert.equal(parts["map-count"].textContent, "No places");
  assert.equal(parts["map-places"].hidden, true);
});
