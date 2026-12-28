// The button of an invitation (static/js/one-tap.js): only the first tap is sent.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SCRIPT = new URL("../../../static/js/one-tap.js", import.meta.url);

test("a second tap is not sent, until the page is shown again", () => {
  const form = new EventTarget();
  const window = new EventTarget();
  const document = { querySelectorAll: (selector) => (selector === "form[data-one-tap]" ? [form] : []) };
  vm.runInNewContext(readFileSync(SCRIPT, "utf-8"), { document, window });
  // dispatchEvent answers false when the submit was stopped.
  const tap = () => form.dispatchEvent(new Event("submit", { cancelable: true }));

  assert.equal(tap(), true);
  assert.equal(tap(), false);
  assert.equal(tap(), false);
  window.dispatchEvent(new Event("pageshow"));
  assert.equal(tap(), true);
});
