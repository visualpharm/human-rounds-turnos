/* usability-round27-rows.test.mjs — usability round 27, the stacked row of a
   public list on a phone.

   J11: a center with its unit under it («Hospital / Hospital de Día») is a
   block of two lines. The piece after it («Con orden») sat beside the block,
   centered on its height, with its comma. A two-line piece is a block of its
   own: it opens its line and the piece after it opens the next one, and
   neither has a comma. The chat panel's container mirror says the same.

   J12: a row whose service's page opens with a notice led with its hours and
   left the notice's title as the last plain line. The title leads the cell,
   in a heavier weight, and the hours follow. Twin:
   tests/test_usability_round27_rows.py.

   Run:  node --test tests/usability-round27-rows.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const JS = read("../static/platform/listing.mjs");
const CSS = read("../static/platform/listing.css");
const CHAT = read("../static/platform/chat-widget.mjs");
const PY = read("../app/patient_web/site_listing_render.py");

// a stacked sentence only, never a doctor's card (tests/usability-round27-review-rows.test.mjs)
const TWO = ".lst-table tr:not(.lst-row-av) td:is(.lst-td-sub,.lst-col-centro):not(.lst-hide-sm):has(.lst-under)";

function rule(src, selector) {
  // the declarations of the rule whose selector list ends with `selector`
  const at = src.indexOf(selector + "{");
  assert.notEqual(at, -1, "no rule for " + selector);
  const from = at + selector.length + 1;
  return src.slice(from, src.indexOf("}", from));
}

for (const [name, src] of [["listing.css", CSS], ["chat-widget.mjs (its container mirror)", CHAT]]) {
  test("J11 " + name + ": a two-line piece is a block, the piece after it opens the next line", () => {
    const block = rule(src, TWO);
    assert.match(block, /display:block!important/);
    assert.match(block, /padding-right:0!important/);
  });

  test("J11 " + name + ": no comma before the two-line piece nor before the piece after it", () => {
    // the first piece SHOWN after it: `~` with the filter, pinned in the review's file
    assert.ok(src.includes(TWO + " ~ :is(td.lst-td-sub,td.lst-col-orden):not("), "no comma on the piece after it");
    assert.ok(src.includes(TWO + "::before,"), "the block itself opens a line: no comma before it");
  });
}

test("J11 line-fit: the piece under a two-line block is a line start, the one after it is not", () => {
  const src = JS.slice(JS.indexOf("// line-fit:start"), JS.indexOf("// line-fit:end"));
  const { lineStarts } = new Function("IntersectionObserver", src + "\nreturn { lineStarts: lineStarts };")(undefined);
  const cell = (cls, rects) => {
    const set = new Set();
    return {
      set,
      matches: (sel) => sel.split(",").some((s) => cls.indexOf(s.trim().replace(/^td\./, "")) !== -1),
      getClientRects: () => rects.map(([left, top, right, bottom]) => ({ left, top, right, bottom, width: right - left })),
      classList: { toggle: (c, on) => { if (on) set.add(c); else set.delete(c); } },
    };
  };
  const row = { children: [
    cell("lst-col-nombre", [[16, 14, 190, 34]]),
    // the center and its unit: one block box, two lines tall
    cell("lst-td-sub lst-col-centro", [[16, 36, 374, 80]]),
    cell("lst-col-orden", [[16, 82, 110, 102]]),
  ] };
  lineStarts([row]);
  assert.deepEqual(row.children.map((c) => c.set.has("lst-ls")), [false, true, true]);
});

test("J12: both engines print the notice's title before the cell of a «proximo» column", () => {
  // (assert.ok over a test(): a failed match would print the whole source)
  assert.ok(/return noticeHtml\(r\[col\.key\]\) \+ proximoCell\(col, r\);/.test(JS), "listing.mjs: title first");
  assert.ok(!/proximoCell\(col, r\) \+ noticeHtml/.test(JS), "listing.mjs: not after the cell");
  assert.ok(/return notice_html\(r\.get\(col\["key"\]\)\) \+ self\._proximo_cell\(col, r\)/.test(PY),
    "site_listing_render.py: title first");
  assert.ok(!/_proximo_cell\(col, r\) \+ notice_html/.test(PY), "site_listing_render.py: not after the cell");
});

test("J12: the title is the cell's lead: its own line, heavier than the hours under it", () => {
  const notice = rule(CSS, ".lst-notice");
  assert.match(notice, /display:block/);
  assert.match(notice, /font-weight:600/);
  assert.match(notice, /color:var\(--text\)/);
  // the hours it leads stay in the regular weight
  assert.match(rule(CSS, ".lst-open"), /font-weight:400/);
});
