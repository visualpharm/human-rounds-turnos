// A press on a server-drawn queue row made before the queue's controller
// mounted is held and runs once the screen is ready — on the row the controller
// redrew, since the pressed button itself is gone by then (2026-11-27: a
// patient's name pressed in the first second of /admin/cola opened nothing).
// Runs the shell's own script (templates/admin/base.html, #hold-clicks) on a
// small stand-in document.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";

const ROOT = new URL("..", import.meta.url);
const read = (p) => fs.readFileSync(new URL(p, ROOT), "utf8");
const SCRIPT = (read("templates/admin/base.html").match(/<script id="hold-clicks">([\s\S]*?)<\/script>/) || ["", ""])[1];

// One simple selector: tag?, then [name] / [name="value"] parts.
function matchesOne(el, sel) {
  const m = sel.trim().match(/^([a-z]*)((?:\[[^\]]+\])*)$/i);
  if (!m) throw new Error("selector " + sel);
  if (m[1] && el.tagName.toLowerCase() !== m[1].toLowerCase()) return false;
  return (m[2].match(/\[[^\]]+\]/g) || []).every((part) => {
    const a = part.slice(1, -1).match(/^([^=]+)(?:="(.*)")?$/);
    const v = el.getAttribute(a[1]);
    return v !== null && (a[2] === undefined || v === a[2]);
  });
}
const matches = (el, sel) => sel.split(",").some((s) => matchesOne(el, s));

class El {
  constructor(tag, attrs = {}) {
    this.tagName = tag.toUpperCase();
    this.attributes = Object.entries(attrs).map(([name, value]) => ({ name, value }));
    this.children = [];
    this.parent = null;
    this.clicks = 0;
    this.disabled = false;
  }
  get id() { return this.getAttribute("id") || ""; }
  getAttribute(n) { const a = this.attributes.find((x) => x.name === n); return a ? a.value : null; }
  setAttribute(n, v) { this.removeAttribute(n); this.attributes.push({ name: n, value: String(v) }); }
  removeAttribute(n) { this.attributes = this.attributes.filter((x) => x.name !== n); }
  append(...kids) { for (const k of kids) { k.parent = this; this.children.push(k); } return this; }
  replaceChildren(...kids) { for (const k of this.children) k.parent = null; this.children = []; this.append(...kids); }
  get isConnected() { let e = this; while (e.parent) e = e.parent; return e.tagName === "BODY"; }
  contains(o) { for (let e = o; e; e = e.parent) if (e === this) return true; return false; }
  closest(sel) { for (let e = this; e; e = e.parent) if (matches(e, sel)) return e; return null; }
  querySelector(sel) {
    for (const k of this.children) {
      if (matches(k, sel)) return k;
      const d = k.querySelector(sel);
      if (d) return d;
    }
    return null;
  }
  getClientRects() { return [{}]; }
  click() { this.clicks += 1; }
}

function page() {
  const listeners = [];
  const timers = [];
  const body = new El("body");
  const window = {};
  const document = { addEventListener: (type, fn) => listeners.push(fn) };
  vm.runInNewContext(SCRIPT, { window, document, setTimeout: (fn) => timers.push(fn), String });
  // a press as the browser delivers it to the capturing listener
  function press(target) {
    const ev = { target, prevented: false, stopped: false,
      preventDefault() { this.prevented = true; }, stopImmediatePropagation() { this.stopped = true; } };
    listeners.forEach((fn) => fn(ev));
    return ev;
  }
  return { body, window, press };
}

const row = (id) => new El("tr", { "data-cola-row": id }).append(
  new El("td").append(
    new El("button", { class: "queue-pat-link", "data-cola-abrir": id }),
    new El("button", { class: "queue-doctor-link", "data-cola-doctor": "d" + id }),
    new El("button", { class: "forecast-bars-btn", "data-forecast-info": "" }),
  ));

function queue() {
  const p = page();
  const host = new El("div", { id: "sec-cola", "data-hold-inside": "[data-cola-abrir],[data-cola-doctor]" });
  host.append(row("7"), row("8"));
  p.body.append(host);
  return Object.assign(p, { host });
}

test("the queue's host names its row buttons as held", () => {
  assert.match(read("templates/admin/cola.html"), /id="sec-cola" data-hold-inside="\[data-cola-abrir\],\[data-cola-doctor\],\[data-cola-settings\]"/);
  assert.ok(SCRIPT.includes("data-hold-inside"));
});

test("a row pressed while the queue loads opens on the redrawn row once it is ready", () => {
  const { host, window, press } = queue();
  window.sanaHoldClicks.arm("sec-cola");
  const pressed = host.querySelector('[data-cola-abrir="8"]');
  const ev = press(pressed);
  assert.ok(ev.prevented && ev.stopped, "the early press is held");
  assert.equal(pressed.getAttribute("aria-busy"), "true");
  // the controller mounts and draws the same rows again
  host.replaceChildren(row("7"), row("8"));
  window.sanaHoldClicks.release("sec-cola", true);
  assert.equal(pressed.clicks, 0, "the button that left the page is not pressed");
  assert.equal(host.querySelector('[data-cola-abrir="8"]').clicks, 1);
  assert.equal(host.querySelector('[data-cola-abrir="7"]').clicks, 0);
  assert.equal(host.querySelector('[data-cola-doctor="d8"]').clicks, 0);
});

test("a row that is not redrawn runs the held press on itself", () => {
  const { host, window, press } = queue();
  window.sanaHoldClicks.arm("sec-cola");
  const doctor = host.querySelector('[data-cola-doctor="d7"]');
  press(doctor);
  window.sanaHoldClicks.release("sec-cola", true);
  assert.equal(doctor.clicks, 1);
  assert.equal(doctor.getAttribute("aria-busy"), null);
});

test("a row the redraw no longer has, or a failed load, runs nothing", () => {
  const gone = queue();
  gone.window.sanaHoldClicks.arm("sec-cola");
  gone.press(gone.host.querySelector('[data-cola-abrir="8"]'));
  gone.host.replaceChildren(row("7"));
  gone.window.sanaHoldClicks.release("sec-cola", true);
  assert.equal(gone.host.querySelector('[data-cola-abrir="7"]').clicks, 0);

  const failed = queue();
  failed.window.sanaHoldClicks.arm("sec-cola");
  const b = failed.host.querySelector('[data-cola-abrir="7"]');
  failed.press(b);
  failed.window.sanaHoldClicks.release("sec-cola", false);
  assert.equal(b.clicks, 0);
});

test("once the screen is ready, and for controls the host does not name, presses pass", () => {
  const { host, window, press } = queue();
  window.sanaHoldClicks.arm("sec-cola");
  assert.equal(press(host.querySelector("[data-forecast-info]")).prevented, false);
  window.sanaHoldClicks.release("sec-cola", true);
  assert.equal(press(host.querySelector('[data-cola-abrir="7"]')).prevented, false);
});
