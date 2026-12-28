// Tests of the tree page: the real tree.js and treeview.js, run on a small
// imitation of the page (only what the scripts use). Run with:
//   node --test family/tests/js/
// The Python tests run them too.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const script = (name) => readFileSync(new URL(`../../../static/js/${name}`, import.meta.url), "utf-8");
const SCRIPTS = [script("treeview.js"), script("tree.js")];

const FAMILY = { x: -1236, y: -40, width: 1973, height: 1374 };
const PEOPLE = {
  lia: { x: -300, y: 960, font: 15, central: true },
  davi: { x: -200, y: 960, font: 14.5 },
  mauro: { x: 700, y: 740, font: 13 },
};
const PHONE = { width: 390, height: 844, drawing: [348, 506] };
const PHONE_ON_ITS_SIDE = { width: 844, height: 390, drawing: [802, 273] };
const COMPUTER = { width: 1280, height: 800, drawing: [1238, 560] };

function element(attributes = {}) {
  const classes = new Set();
  const listeners = {};
  return {
    classList: {
      add: (name) => classes.add(name),
      remove: (name) => classes.delete(name),
      contains: (name) => classes.has(name),
      toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)),
    },
    getAttribute: (name) => String(attributes[name]),
    setAttribute: (name, value) => (attributes[name] = value),
    addEventListener: (type, listener) => (listeners[type] ||= []).push(listener),
    fire: (type, event = {}) => (listeners[type] || []).forEach((listener) => listener({ type, preventDefault() {}, ...event })),
  };
}

const box = (left, top, width, height) => ({ left, top, width, height, right: left + width, bottom: top + height });

// Opens the page and returns what a visitor could do and see.
function openTree(screen, { search = "", top = 200 } = {}) {
  const parts = {};
  for (const id of ["tree-frame", "tree-hint", "tree-strings", "tree-zoom-in", "tree-zoom-out", "tree-fit", "tree-full"]) {
    parts[id] = element();
  }
  parts["tree-strings"].textContent = "{}";
  const svg = (parts["family-tree"] = element({ viewBox: Object.values(FAMILY).join(" ") }));
  svg.viewBox = { baseVal: { ...FAMILY } };
  svg.getBoundingClientRect = () => box(20, top, ...screen.drawing);

  // Like the browser: the drawing is as large as fits, and centred.
  function drawn() {
    const [x, y, width, height] = svg.getAttribute("viewBox").split(" ").map(Number);
    const [across, down] = screen.drawing;
    return { x: x + width / 2, y: y + height / 2, scale: Math.min(across / width, down / height) };
  }

  const delays = []; // of the timers, in milliseconds
  const scrolls = []; // what was brought into the visible part of the page
  const links = Object.entries(PEOPLE).map(([id, person]) => {
    const link = element({ "data-id": id });
    if (person.central) {
      link.classList.add("central");
    }
    const dot = element({ cx: person.x, cy: person.y });
    const text = element({ "font-size": person.font });
    link.querySelector = (selector) => (selector === "text" ? text : dot);
    link.closest = () => link;
    link.getBoundingClientRect = () => {
      const { x, y, scale } = drawn();
      const [across, down] = screen.drawing;
      const left = 20 + across / 2 + (person.x - 35 - x) * scale;
      return box(left, top + down / 2 + (person.y - 35 - y) * scale, 70 * scale, 110 * scale);
    };
    link.scrollIntoView = () => scrolls.push(id);
    link.focus = () => svg.fire("focusin", { target: link });
    return link;
  });
  const byId = (id) => links.find((link) => link.getAttribute("data-id") === id);
  svg.querySelectorAll = () => links;
  svg.querySelector = (selector) => byId(/data-id="([^"]*)"/.exec(selector)[1]) || null;

  parts["tree-frame"].scrollIntoView = (options) => scrolls.push(options);
  // On phones the menu is a bar at the bottom of the screen; on computers it is at the top.
  const menu = element();
  menu.getBoundingClientRect = () =>
    screen.width <= 720 ? box(0, screen.height - 61, screen.width, 61) : box(300, 0, 300, 46);

  const page = Object.assign(element(), {
    body: element(),
    getElementById: (id) => parts[id],
    querySelector: () => menu,
  });
  const window = {
    document: page,
    location: { search },
    URLSearchParams,
    setTimeout: (_run, delay) => delays.push(delay),
    clearTimeout,
    innerHeight: screen.height,
    addEventListener: (type, listener) => (window[`on${type}`] = listener),
  };
  window.window = window.self = window;
  vm.createContext(window);
  SCRIPTS.forEach((code) => vm.runInContext(code, window));

  return {
    drawn,
    scrolls,
    delays,
    scrollOverTree: () => {
      const event = { pointerId: 1, pointerType: "touch", clientX: 0, clientY: 0, button: 0 };
      svg.fire("pointerdown", event);
      svg.fire("pointercancel", event); // the browser takes the finger to scroll the page
    },
    press: (id) => parts[id].fire("click"),
    key: (key) => { page.fire("keydown", { key }); svg.fire("keydown", { key }); },
    // A key moves the focus to a person; or a mouse or a finger does.
    tabTo: (id) => { page.fire("keydown", { key: "Tab" }); byId(id).focus(); },
    pointTo: (id) => {
      const event = { pointerId: 1, pointerType: "touch", clientX: 0, clientY: 0, button: 0 };
      page.fire("pointerdown", event);
      svg.fire("pointerdown", event);
      svg.fire("pointerup", event);
      byId(id).focus();
    },
    // Another tab or window; the browser gives the focus back to the same person.
    leave: () => window.onblur && window.onblur(),
    comeBackTo: (id) => byId(id).focus(),
    resize: (other) => { screen = other; window.innerHeight = other.height; window.onresize(); },
  };
}

function assertCentredOn(id, { x, y, scale }) {
  assert.deepEqual([Math.round(x), Math.round(y)], [PEOPLE[id].x, PEOPLE[id].y]);
  assert.ok(Math.abs(PEOPLE[id].font * scale - 14) < 0.01, `name of ${PEOPLE[id].font * scale} px`);
}

function assertWholeFamily({ x, y, scale }, [width, height]) {
  assert.deepEqual([x, y], [FAMILY.x + FAMILY.width / 2, FAMILY.y + FAMILY.height / 2]);
  assert.ok(Math.abs(scale - Math.min(width / FAMILY.width, height / FAMILY.height)) < 1e-6);
}

test("a phone opens on the central person, upright or on its side", () => {
  assertCentredOn("lia", openTree(PHONE).drawn());
  assertCentredOn("lia", openTree(PHONE_ON_ITS_SIDE).drawn());
});

test("a computer opens on the whole family", () => {
  assertWholeFamily(openTree(COMPUTER).drawn(), COMPUTER.drawing);
});

test("the address opens the tree on the person it names", () => {
  assertCentredOn("mauro", openTree(PHONE, { search: "?person=mauro" }).drawn());
  assertCentredOn("mauro", openTree(COMPUTER, { search: "?person=mauro" }).drawn());
});

test("the keyboard reaching a person out of view centres them, with the same zoom", () => {
  const tree = openTree(PHONE);
  const { scale } = tree.drawn();

  tree.tabTo("mauro");

  const after = tree.drawn();
  assert.deepEqual([Math.round(after.x), Math.round(after.y)], [PEOPLE.mauro.x, PEOPLE.mauro.y]);
  assert.ok(Math.abs(after.scale - scale) < 1e-6);
  assert.deepEqual(tree.scrolls, ["mauro"]);
});

test("the tree stays still for a person already in view, and for a mouse or a finger", () => {
  const tree = openTree(PHONE);

  tree.tabTo("davi");
  assertCentredOn("lia", tree.drawn());
  tree.pointTo("mauro");
  assertCentredOn("lia", tree.drawn());
  assert.deepEqual(tree.scrolls, ["davi"]); // nothing scrolls for a finger
});

test("coming back from another tab moves nothing, and the next Tab key works", () => {
  const tree = openTree(PHONE);
  tree.tabTo("davi");
  tree.key("Control"); // Ctrl + Tab, to another tab
  const [before, scrolled] = [tree.drawn(), tree.scrolls.length];

  tree.leave();
  tree.comeBackTo("mauro"); // focused, but dragged out of view
  assert.deepEqual(tree.drawn(), before);
  assert.equal(tree.scrolls.length, scrolled);

  tree.tabTo("mauro");
  assert.equal(Math.round(tree.drawn().x), PEOPLE.mauro.x);
});

test("the Tab key works right after a press, and after coming back with the focus elsewhere", () => {
  const pressed = openTree(PHONE);
  pressed.pointTo("lia");
  pressed.tabTo("mauro");
  assert.equal(Math.round(pressed.drawn().x), PEOPLE.mauro.x);

  const back = openTree(PHONE);
  back.leave();
  back.tabTo("mauro");
  assert.equal(Math.round(back.drawn().x), PEOPLE.mauro.x);
});

test("after the Tab key, + goes to the person with the focus", () => {
  const tree = openTree(COMPUTER);
  tree.tabTo("mauro");
  tree.press("tree-zoom-in");

  const { x, y } = tree.drawn();
  assert.deepEqual([Math.round(x), Math.round(y)], [PEOPLE.mauro.x, PEOPLE.mauro.y]);
});

test("the page scrolls when the bar at the bottom covers the name", () => {
  // The name ends 70 px below the middle of the drawing.
  const visible = { width: 360, height: 640, drawing: [318, 384] };
  const covered = { width: 360, height: 560, drawing: [318, 336] };

  assert.equal(openTree(visible, { top: 298 }).scrolls.length, 0);
  assert.equal(openTree(covered, { top: 298 }).scrolls.length, 1);
});

test("the hint of the two fingers stays long enough to read it", () => {
  const tree = openTree(PHONE);
  tree.scrollOverTree();

  assert.equal(tree.delays.length, 1);
  assert.ok(tree.delays[0] >= 4000 && tree.delays[0] <= 5000);
});

test("a window made narrow and wide again goes back to the whole family", () => {
  const tree = openTree(COMPUTER);
  tree.resize({ width: 500, height: 800, drawing: [458, 480] });
  assertCentredOn("lia", tree.drawn());
  tree.resize(COMPUTER);
  assertWholeFamily(tree.drawn(), COMPUTER.drawing);
});

test("a visitor who moved the tree keeps their place when the size changes", () => {
  const tree = openTree(PHONE);
  tree.key("ArrowRight");
  const before = tree.drawn();
  tree.resize(COMPUTER);
  const after = tree.drawn();

  assert.ok(Math.abs(before.x - after.x) < 1e-6 && Math.abs(before.scale - after.scale) < 1e-6);
});

test("Whole family shows everybody, and stays when the phone turns", () => {
  const tree = openTree(PHONE);
  tree.press("tree-fit");
  assertWholeFamily(tree.drawn(), PHONE.drawing);
  tree.resize(PHONE_ON_ITS_SIDE);
  assertWholeFamily(tree.drawn(), PHONE_ON_ITS_SIDE.drawing);
});
