import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { close, groupedItems, mount, normalizeItems } from "../static/platform/photo-zoom.mjs";

class Classes {
  constructor() { this.values = new Set(); }
  add(name) { this.values.add(name); }
  remove(name) { this.values.delete(name); }
  contains(name) { return this.values.has(name); }
}

class Node {
  constructor(tag) {
    this.tagName = tag;
    this.children = [];
    this.attrs = new Map();
    this.listeners = new Map();
    this.classList = new Classes();
    this.style = {};
    this.parentNode = null;
    this.focused = false;
  }
  appendChild(node) { node.parentNode = this; this.children.push(node); return node; }
  append(...nodes) { nodes.forEach((node) => this.appendChild(node)); }
  removeChild(node) { this.children.splice(this.children.indexOf(node), 1); node.parentNode = null; }
  setAttribute(key, value) { this.attrs.set(key, String(value)); }
  getAttribute(key) { return this.attrs.get(key) || ""; }
  removeAttribute(key) { this.attrs.delete(key); }
  addEventListener(type, listener) { this.listeners.set(type, (this.listeners.get(type) || []).concat(listener)); }
  focus() { this.focused = true; }
  closest(selector) { return selector === "[data-photozoom]" && this.attrs.has("data-photozoom") ? this : null; }
}

class Document {
  constructor() {
    this.head = new Node("head");
    this.body = new Node("body");
    this.documentElement = new Node("html");
    this.listeners = new Map();
    this.triggers = [];
    this.activeElement = new Node("button");
  }
  createElement(tag) { return new Node(tag); }
  getElementById(id) {
    const find = (node) => node.attrs.get("id") === id ? node : node.children.map(find).find(Boolean);
    return find(this.head) || find(this.body);
  }
  querySelectorAll(selector) { return selector === "[data-photozoom]" ? this.triggers : []; }
  addEventListener(type, listener) { this.listeners.set(type, (this.listeners.get(type) || []).concat(listener)); }
  removeEventListener(type, listener) { this.listeners.set(type, (this.listeners.get(type) || []).filter((item) => item !== listener)); }
}

function trigger(src, group = "") {
  const node = new Node("a");
  node.setAttribute("data-photozoom", "");
  node.setAttribute("href", src);
  if (group) node.setAttribute("data-photozoom-group", group);
  return node;
}

test("gallery arrows are the Icons8 arrow of the project pack as a mask, never a typed glyph", async () => {
  const { readFileSync } = await import("node:fs");
  const source = readFileSync(new URL("../static/platform/photo-zoom.mjs", import.meta.url), "utf8");
  assert.match(source, /\.pz-prev,\.pz-next\{[^}]*width:52px;height:52px;font-size:0\}/);
  assert.match(source, /\.pz-prev::before,\.pz-next::before\{[^}]*mask:url\(\/static\/icons\/dir-card-arrow-sf-regular\.svg\)/);
  assert.match(source, /\.pz-prev::before\{transform:rotate\(180deg\)\}/);
  assert.match(source, /button\(doc, "pz-prev", "", "Foto anterior"\)/);
  assert.match(source, /button\(doc, "pz-next", "", "Foto siguiente"\)/);
  assert.doesNotMatch(source, /[‹›]/);
});

test("normalization and grouped galleries keep only usable same-group items", () => {
  assert.deepEqual(normalizeItems(["/one.jpg", { src: "/two.jpg", alt: "Two" }, {}]), [
    { src: "/one.jpg", alt: "" }, { src: "/two.jpg", alt: "Two" },
  ]);
  const doc = new Document();
  const bad = trigger("", "gallery");
  const selected = trigger("/two.jpg", "gallery");
  const other = trigger("/outside.jpg", "other");
  doc.triggers = [bad, selected, other];
  assert.deepEqual(groupedItems(doc, selected), { items: [{ src: "/two.jpg", alt: "" }], index: 0 });
});

test("mounted viewer is idempotent and preserves gallery navigation, focus, and scroll", () => {
  const doc = new Document();
  const one = trigger("/one.jpg", "gallery");
  const two = trigger("/two.jpg", "gallery");
  doc.triggers = [one, two];
  doc.documentElement.style.overflow = "scroll";
  const viewer = mount(doc);
  assert.equal(mount(doc), viewer);
  assert.equal(doc.listeners.get("click").length, 1);
  let prevented = false;
  viewer.handleClick({ target: two, button: 0, preventDefault() { prevented = true; } });
  assert.equal(prevented, true);
  assert.equal(viewer.state.index, 1);
  assert.equal(doc.documentElement.style.overflow, "hidden");
  viewer.onKey({ key: "ArrowRight" });
  assert.equal(viewer.state.index, 0, "next wraps within its own gallery");
  viewer.touchStart({ touches: [{ clientX: 100 }] });
  viewer.touchEnd({ changedTouches: [{ clientX: 20 }] });
  assert.equal(viewer.state.index, 1, "swipe advances");
  viewer.onKey({ key: "Escape" });
  assert.equal(viewer.state.open, false);
  assert.equal(doc.documentElement.style.overflow, "scroll");
  assert.equal(two.focused, true, "focus returns to the original trigger");
  viewer.destroy();
  assert.equal(doc.listeners.get("click").length, 0);
  assert.notEqual(mount(doc), viewer, "destroy permits a clean remount");
});

test("the Original / What the AI sees switch exists only with a masked copy and always opens on the original", () => {
  const doc = new Document();
  const plain = trigger("/plain.jpg");
  const withMask = trigger("/scan.jpg");
  withMask.setAttribute("data-photozoom-masked", "/scan/masked");
  doc.triggers = [plain, withMask];
  const viewer = mount(doc);
  viewer.handleClick({ target: plain, button: 0, preventDefault() {} });
  assert.equal(viewer.state.view, "original");
  assert.equal(viewer.elements.overlay.classList.contains("pz-has-seg"), false, "no masked copy: no switch");
  viewer.onKey({ key: "Escape" });
  viewer.handleClick({ target: withMask, button: 0, preventDefault() {} });
  assert.equal(viewer.elements.overlay.classList.contains("pz-has-seg"), true);
  assert.equal(viewer.elements.image.src, "/scan.jpg");
  viewer.view("masked");
  assert.equal(viewer.elements.image.src, "/scan/masked");
  assert.equal(viewer.elements.masked.getAttribute("aria-pressed"), "true");
  viewer.view("original");
  assert.equal(viewer.elements.image.src, "/scan.jpg");
  viewer.view("masked");
  viewer.onKey({ key: "Escape" });
  viewer.handleClick({ target: withMask, button: 0, preventDefault() {} });
  assert.equal(viewer.elements.image.src, "/scan.jpg", "reopening starts on the original");
});

test("destroying an open viewer restores the page and makes its controller inert", () => {
  const doc = new Document();
  const link = trigger("/one.jpg");
  doc.triggers = [link];
  doc.documentElement.style.overflow = "auto";
  const viewer = mount(doc);
  viewer.open("/one.jpg", { trigger: link });
  viewer.destroy();
  assert.equal(doc.documentElement.style.overflow, "auto");
  assert.equal(link.focused, true);
  assert.equal(viewer.open("/two.jpg"), false);
});

test("modified or already-handled anchor clicks retain their native fallback", () => {
  const doc = new Document();
  const link = trigger("/original.jpg");
  doc.triggers = [link];
  const viewer = mount(doc);
  let prevented = false;
  viewer.handleClick({ target: link, button: 0, ctrlKey: true, preventDefault() { prevented = true; } });
  viewer.handleClick({ target: link, button: 0, defaultPrevented: true, preventDefault() { prevented = true; } });
  assert.equal(prevented, false);
  assert.equal(viewer.state.open, false);
  close();
});

// Usability round 23 J5: the pt demo's viewer said «Cerrar» — the intake
// module's catalog ships only es/en. The patient labels come from the platform
// catalog (generated in every language); the intake key is the second choice.
async function labelsWith(catalog) {
  const stub = "data:text/javascript," + encodeURIComponent(
    "const C=" + JSON.stringify(catalog) + ";export function t(k,v,f){return Object.prototype.hasOwnProperty.call(C,k)?C[k]:f;}");
  const prior = globalThis.SANA_STATIC;
  globalThis.SANA_STATIC = { "platform/i18n.mjs": stub };
  try {
    const doc = new Document();
    const link = trigger("/one.jpg");
    doc.triggers = [link];
    const viewer = mount(doc);
    viewer.handleClick({ target: link, button: 0, preventDefault() {} });
    const el = viewer.elements;
    // yield to the event loop (no timer) until the catalog import has landed
    for (let i = 0; i < 20000 && el.close.getAttribute("aria-label") === "Cerrar"; i++)
      await new Promise((r) => setImmediate(r));
    const labels = { close: el.close.getAttribute("aria-label"), next: el.next.getAttribute("aria-label") };
    viewer.destroy();
    return labels;
  } finally {
    globalThis.SANA_STATIC = prior;
  }
}

test("round 23: the viewer's patient labels come from the platform catalog, every language", async () => {
  const pt = await labelsWith({ "page.photo.close": "Fechar", "page.photo.prev": "Foto anterior",
    "page.photo.next": "Próxima foto" });
  assert.equal(pt.close, "Fechar");
  assert.equal(pt.next, "Próxima foto");
  // the castellano fallback, never the key, when the catalog lacks them
  const none = await labelsWith({ "intake.photozoom.original": "Original" });
  assert.equal(none.next, "Foto siguiente");
  // one source: the intake module no longer carries its own copies
  const src = readFileSync(new URL("../static/platform/photo-zoom.mjs", import.meta.url), "utf8");
  assert.doesNotMatch(src, /intake\.photozoom\.(prev|next)|intake\.common\.close/);
});
