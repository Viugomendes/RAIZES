// Runs the browser scripts under Node for the Python tests.
// Reads {"task": ..., "data": ..., ...} on stdin and prints the result as JSON.
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");
const staticDir = path.join(__dirname, "..", "..", "..", "static", "js");
const Kinship = require(path.join(staticDir, "kinship.js"));
const Mural = require(path.join(staticDir, "mural.js"));
const Search = require(path.join(staticDir, "search.js"));
const Header = require(path.join(staticDir, "header.js"));
const Theme = require(path.join(staticDir, "theme.js"));
const Carousel = require(path.join(staticDir, "carousel.js"));
const TreeView = require(path.join(staticDir, "treeview.js"));

let input = "";
process.stdin.on("data", (chunk) => (input += chunk));
process.stdin.on("end", () => {
  const request = JSON.parse(input);
  const data = request.data;
  let result;
  if (request.task === "kinship") {
    const graph = new Kinship.FamilyGraph(data);
    result = {};
    for (const person of data.people) {
      result[person.id] = graph.walk(person.id);
    }
  } else if (request.task === "mural") {
    result = request.days.map((day) => Mural.buildMural(data, day));
  } else if (request.task === "mural-page") {
    // Opens the news page on each day, on a small imitation of the page.
    // start() reads the clock of the browser: it says noon of that day.
    const RealDate = Date;
    const attributes = { "data-lang": request.lang, "data-root": request.root };
    result = request.days.map(({ y, m, d }) => {
      global.Date = class extends RealDate {
        constructor(...values) {
          super(...(values.length ? values : [y, m - 1, d, 12]));
        }
      };
      const parts = { mural: {}, "mural-strings": { textContent: JSON.stringify(request.strings) } };
      Mural.start({
        documentElement: { getAttribute: (name) => attributes[name] },
        getElementById: (id) => parts[id],
      }, data);
      return parts.mural.innerHTML;
    });
  } else if (request.task === "search") {
    const index = Search.buildIndex(data);
    result = request.criteria.map((criteria) => Search.filterPeople(index, criteria).map((entry) => entry.person.id));
  } else if (request.task === "recipes") {
    result = request.texts.map((text) => Search.filterRecipes(data, text).map((recipe) => recipe.slug));
  } else if (request.task === "quick-search") {
    const index = Search.buildIndex(data);
    result = request.texts.map((text) => {
      const found = Header.suggest(Search, index, text);
      return {
        people: found.people.map((person) => person.id),
        details: found.people.map(Header.detail),
        total: found.total,
        seeAll: Header.seeAllUrl(request.searchHref, text),
      };
    });
  } else if (request.task === "active-filters") {
    result = request.criteria.map((criteria) => Search.activeFilters(criteria));
  } else if (request.task === "initial-text") {
    result = request.searches.map((search) => Search.initialText(search));
  } else if (request.task === "search-without-kinship") {
    // As in the browser when kinship.js is not on the page (the header search).
    const context = { self: { Raizes: require(path.join(staticDir, "common.js")) }, URLSearchParams };
    vm.runInNewContext(fs.readFileSync(path.join(staticDir, "search.js"), "utf-8"), context);
    const index = context.self.RaizesSearch.buildIndex(data);
    result = {
      found: context.self.RaizesSearch.filterPeople(index, request.criteria).map((entry) => entry.person.id),
      kinship: index.some((entry) => entry.distance !== undefined || entry.generation !== undefined),
    };
  } else if (request.task === "script-loader") {
    // Scripts settle only when the test says so, as on a slow network.
    const added = [];
    const pending = {};
    const log = [];
    const load = Header.scriptLoader((src, settled) => {
      added.push(src);
      pending[src] = settled;
    });
    const settle = (src, ok) => { const settled = pending[src]; delete pending[src]; settled(ok); };
    load(["data", "common", "search"], (ok) => log.push(["first", ok]));
    settle("data", false);
    load(["data", "common", "search"], (ok) => log.push(["reopened while loading", ok]));
    settle("common", true);
    settle("search", true);
    const afterFirst = added.slice();
    load(["data", "common", "search"], (ok) => log.push(["retry", ok]));
    settle("data", true);
    result = { afterFirst, added, log };
  } else if (request.task === "carousel") {
    // A fixed sequence of "random" numbers, so the order can be checked.
    const numbers = request.random.slice();
    const random = () => numbers.shift();
    result = {
      shuffled: Carousel.shuffle(request.items, random),
      untouched: request.items,
      shuffledByChance: Carousel.shuffle(request.items).slice().sort(),
      rounds: request.widths.map(([row, screen]) => Carousel.roundsToFill(row, screen)),
      durations: request.rounds.map(Carousel.duration),
      moves: (request.moves || []).map(([count, reduce]) => Carousel.moves(count, reduce)),
      centred: (request.centred || []).map(([left, card, screen]) => Carousel.centred(left, card, screen)),
      phases: (request.phases || []).map(([shift, round]) => Carousel.phase(shift, round)),
    };
  } else if (request.task === "carousel-slid") {
    result = request.slides.map(([from, moved, round]) => Carousel.slid(from, moved, round));
  } else if (request.task === "carousel-pause") {
    const element = (attributes) => {
      const classes = new Set();
      return {
        hidden: true,
        classList: { toggle: (name, on) => (on ? classes.add(name) : classes.delete(name)), contains: (name) => classes.has(name) },
        getAttribute: (name) => attributes[name],
        setAttribute: (name, value) => { attributes[name] = value; },
        addEventListener(type, listener) { this[type] = listener; },
      };
    };
    const button = element({ "data-pause": "Pause", "data-play": "Play" });
    const section = element({});
    const state = () => [button.hidden, button.getAttribute("aria-label"), section.classList.contains("is-paused")];
    Carousel.pauseButton(button, section);
    result = [state()];
    button.click();
    result.push(state());
    button.click();
    result.push(state());
  } else if (request.task === "tree-view") {
    result = request.calls.map(([name, ...args]) => TreeView[name](...args));
  } else if (request.task === "theme") {
    result = request.steps.map(([current, prefersDark]) => Theme.nextTheme(current, prefersDark));
  } else {
    throw new Error("unknown task " + request.task);
  }
  process.stdout.write(JSON.stringify(result));
});
