// "Copy message" on the page of an invitation (access/static/access/panel.js).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SCRIPT = new URL("../../../access/static/access/panel.js", import.meta.url);

/** The page with one message; `clipboard` is what this browser offers. */
function openPage(clipboard) {
  const page = new EventTarget();
  const box = { value: "Oi, Lia!", events: [], focus: () => box.events.push("focus"), select: () => box.events.push("select") };
  const status = { textContent: "" };
  const button = {
    hidden: true,
    dataset: { copy: "message-es", copied: "Copied.", selectIt: "Press Ctrl+C." },
    closest: (selector) => (selector === "section" ? { querySelector: (inner) => (inner === "[role=status]" ? status : null) } : null),
    matches: (selector) => selector === "[data-copy]",
  };
  const document = {
    querySelectorAll: (selector) => (selector === "[data-copy]" ? [button] : []),
    getElementById: (id) => (id === "message-es" ? box : null),
    addEventListener: (type, listener) => page.addEventListener(type, (event) => listener(event.detail)),
  };
  vm.runInNewContext(readFileSync(SCRIPT, "utf-8"), { document, window: {}, navigator: { clipboard } });
  const click = async () => {
    page.dispatchEvent(new CustomEvent("click", { detail: { target: button } }));
    await new Promise((resolve) => setImmediate(resolve)); // the clipboard answers later
  };
  return { box, status, button, click };
}

test("a click copies the message and says so", async () => {
  const copied = [];
  const { box, status, button, click } = openPage({ writeText: async (text) => void copied.push(text) });
  assert.equal(button.hidden, false);

  await click();

  assert.deepEqual(copied, ["Oi, Lia!"]);
  assert.equal(status.textContent, "Copied.");
  assert.deepEqual(box.events, []);
});

for (const [name, clipboard] of [
  ["without a clipboard", undefined],
  ["when the browser refuses", { writeText: () => Promise.reject(new Error("denied")) }],
]) {
  test(`${name}, the message is selected and the page says how to copy it`, async () => {
    const { box, status, click } = openPage(clipboard);

    await click();

    assert.deepEqual(box.events, ["focus", "select"]);
    assert.equal(status.textContent, "Press Ctrl+C.");
  });
}
