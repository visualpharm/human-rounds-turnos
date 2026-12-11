// usability-round28b-widget.test.mjs — the widget side of the 28b rerun of
// usability round 28.
//   J13: the floating «Chateá con IA» button stood flush against the end of a
//        line («Lunes a viernes, de 7 a 14», «Oído, nariz y garganta» at 390):
//        the line read as cut. The button now keeps clear ground around it,
//        and a short line between two probe points is found too.
//   J17: «Hospital, Con orden» — no comma beside a centre shown in the row,
//        on one line or two; the widget's copy of the listing rule says the same.
//   J3:  an answer that ends at a colon announces what follows; with nothing
//        under it the widget never splits it into an intro of nothing.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const widget = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");
const listing = readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");

function between(src, from, to) {
  const a = src.indexOf(from);
  const b = src.indexOf(to, a);
  assert.ok(a !== -1 && b !== -1, "could not find " + from + " … " + to);
  return src.slice(a, b);
}

// The launcher of a 390px phone: 164 x 44, 12px from the right and bottom edges.
const LAUNCHER = { left: 214, top: 788, right: 378, bottom: 832, width: 164, height: 44 };

function box(left, top, right, bottom) {
  return { left, top, right, bottom, width: right - left, height: bottom - top };
}

/** `contentUnder` over a page made of one-line text elements. */
function under(lines) {
  const els = lines.map((rect) => ({ tagName: "SPAN", rect, firstChild: { nodeType: 3, nodeValue: "texto", rects: [rect], nextSibling: null } }));
  const document = {
    documentElement: {}, body: {},
    createRange: () => ({ selectNodeContents(n) { this.n = n; }, getClientRects() { return this.n.rects; } }),
    elementsFromPoint: (x, y) => els.filter((e) => x >= e.rect.left && x < e.rect.right && y >= e.rect.top && y < e.rect.bottom),
  };
  const launcher = { contains: () => false };
  const src = between(widget, "var ASIDE_MEDIA", "function launcherAside(");
  return new Function("document", "launcher", src + "\nreturn contentUnder;")(document, launcher)(LAUNCHER);
}

test("J13: a line that ends flush against the button counts as under it", () => {
  assert.equal(under([box(56, 804, 216, 826)]), true, "two pixels under the button's left edge");
  assert.equal(under([box(56, 804, 213, 826)]), true, "ending right at the button's edge");
  assert.equal(under([box(56, 804, 209, 826)]), true, "a hair before the button");
});

test("J13: a line well clear of the button leaves it shown", () => {
  assert.equal(under([box(16, 804, 180, 826)]), false);
  assert.equal(under([box(16, 740, 374, 762)]), false, "the line above, with room");
});

test("J13: a short line between two probe points is still found", () => {
  assert.equal(under([box(262, 801, 300, 819)]), true);
});

test("J17: no comma beside a centre the row shows, in the listing and in the widget's copy", () => {
  const rule = ".lst-table tr td:is(.lst-col-centro,.lst-td-sub):not(.lst-hide-sm):not(:empty) ~ td.lst-col-orden::before{content:none!important;}";
  const flat = (css) => css.replace(/\s*([{};,~])\s*/g, "$1").replace(/;}/g, "}");
  assert.ok(flat(listing).includes(flat(rule)), "listing.css lacks the rule");
  assert.ok(flat(widget).includes(flat(rule)), "the widget's copy lacks the rule");
});

test("J3: an answer that only announces is never split into an intro and nothing", () => {
  const src = between(widget, "function partirEnDosPuntos(", "function addTurnosEnRespuesta(");
  const partir = new Function(src + "\nreturn partirEnDosPuntos;")();
  assert.equal(partir("Estos son los horarios:"), null);
  assert.equal(partir("Hola.\n\nLos turnos disponibles son:"), null);
});
