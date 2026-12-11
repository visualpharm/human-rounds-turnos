/* listing-line-dots.test.mjs — a card's line on a phone has NO «·» between
   its pieces (the product owner, 2026-12-01; it replaces the dots of
   2026-11-16): «Medicina general, Lakeview Clinic» and the «Con orden» mark
   after a gap, «Name, Specialty», and «Mañana de 8 a 12» over «sin turno,
   por llegada». Each test fails on the listing that drew the dots. The
   texts themselves are held by tests/copy-lint.test.mjs.

   Run:  node --test tests/listing-line-dots.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const SRC = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8") +
  "\n" + readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8")
    .replace(/\\/g, "\\\\").replace(/"/g, '\\"');
const CHAT = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");

for (const [name, src] of [["listing.mjs", SRC], ["chat-widget.mjs (its container mirror)", CHAT]]) {
  test(`${name}: no «·» is drawn between the pieces of a line`, () => {
    assert.doesNotMatch(src, /content:\\"(?:\\\\00a0)?·\\"/);
    assert.doesNotMatch(src, /content:\\"\\\\0*b7/i);
  });

  test(`${name}: the comma belongs to the piece AFTER it and a piece that opens a line has none`, () => {
    // Usability round 26 (J7): «Zoonosis,» and «Clínica Riverside,» ended a
    // line when the next piece went down. No piece of a line ends in a comma
    // of its own any more...
    assert.doesNotMatch(src, /td\.lst-col-nombre[^{}]*::after\{content:\\",\\"/);
    assert.doesNotMatch(src, /td\.lst-td-sub[^{}]*::after\{content:\\",\\"/);
    assert.doesNotMatch(src, /td\.lst-col-centro[^{}]*::after\{content:\\",\\"/);
    // ...the piece after carries it, hung into the 10px gap the piece before leaves
    assert.ok(src.includes("tr:not(.lst-row-av) td.lst-col-nombre ~ td.lst-td-sub:not(.lst-hide-sm):not(:empty)::before,"));
    assert.ok(src.includes("tr:not(.lst-row-av) td.lst-col-nombre ~ td.lst-col-orden:not(:empty)::before,"));
    assert.ok(src.includes("td.lst-td-sub:not(.lst-hide-sm):not(:empty) ~ td.lst-col-orden:not(:empty)::before{content:\\\",\\\";display:inline-block;width:10px;margin-left:-10px;text-align:left;"));
    assert.ok(src.includes("td.lst-td-sub:not(.lst-hide-sm):not(:empty):has(~ td.lst-col-orden:not(:empty)){padding-right:10px;box-sizing:border-box"));
    assert.ok(src.includes("tr:not(.lst-row-av) td.lst-col-nombre:has(~ td.lst-col-orden:not(:empty)),"));
    // a piece that opens a line: marked by the line-fit pass, no comma
    assert.match(src, /\.lst-table tr td\.lst-ls::before\{content:none!important;?\}/);
    // a name that is a line of its own (glyph, hint line): the next piece opens a line
    assert.ok(src.includes("td.lst-col-nombre:has(.lst-linkcell--ico,.lst-under) ~ :is(td.lst-td-sub,td.lst-col-orden):not(td.lst-td-sub:not(.lst-hide-sm):not(:empty) ~ td)::before{content:none!important"));
    // «Name, Specialty» is one run of text with no break between the two
    assert.ok(src.includes(".lst-person-copy>span:first-child:has(+ .lst-person-specialty)::after{content:\\\",\\\""));
  });

  test(`${name}: the hung comma is clipped where a line starts at the row's edge`, () => {
    // 4px of padding (the focus ring's room) against a comma whose ink ends
    // 6px left of its piece
    assert.match(src, /\.lst-table tr\{padding:14px calc\(var\(--lst-row-pad-x,0px\) \+ 4px\)/);
  });

  test(`${name}: the row still clips sideways`, () => {
    assert.match(src, /\.lst-table tr\{overflow-x:clip;?\}/);
    assert.match(src, /@supports not \(overflow-x:clip\)\{\.lst-table tr\{overflow:hidden;?\}\}/);
  });

  test(`${name}: no indent left — no 10px gap`, () => {
    assert.doesNotMatch(src, /td\.lst-td-sub\{[^}]*margin-left:10px/);
    assert.doesNotMatch(src, /td\.lst-col-orden\{[^}]*margin-left:10px/);
  });

  test(`${name}: a center's name wraps whole and an empty place cell takes no room`, () => {
    assert.match(src, /tr:not\(\.lst-row-av\) td\.lst-td-sub:not\(\.lst-hide-sm\):not\(:empty\)\{display:inline-block;max-width:100%/);
    assert.ok(src.includes("td.lst-td-sub:empty{display:none"));
  });
}

// The line-fit pass (inside the pair-fit block, so the server's page runs it
// before the module arrives) run against a fake row: each cell is a list of
// line boxes, as getClientRects() gives them.
test("line-fit marks the pieces that open a line (.lst-ls) and unmarks the ones that do not", () => {
  const { lineStarts, cell } = lineFit();
  // «Urgencias odontológicas,» / «Clínica Riverside,» / «Con orden»: the name
  // wraps onto two lines, the center follows on the second, the mark goes down
  const row = [
    cell("lst-td-link lst-col-nombre", [[0, 0, 300], [24, 0, 80]]),
    cell("lst-td-sub lst-col-area lst-hide-sm", []),
    cell("lst-td-sub lst-col-centro", [[24, 90, 150]], true),
    cell("lst-td-orden lst-col-orden", [[48, 0, 110]]),
    cell("lst-td-proximo lst-col-proximo", [[80, 0, 200]]),
  ];
  lineStarts([{ children: row }]);
  assert.deepEqual(row.map((c) => c.set.has("lst-ls")), [false, false, false, true, false]);
  // a name with a block inside leaves an empty box on the next line: it is not a piece before
  const glyph = [
    cell("lst-td-link lst-col-nombre", [[0, 58, 0], [0, 58, 200], [24, 58, 0]]),
    cell("lst-td-sub lst-col-lugar", [[24, 58, 180]]),
    cell("lst-td-orden lst-col-orden", [[24, 248, 110]]),
  ];
  lineStarts([{ children: glyph }]);
  assert.deepEqual(glyph.map((c) => c.set.has("lst-ls")), [false, true, false]);
});

// The line-fit code between its two markers, run against fake rows. `log`
// takes every box read ("r") and every class write ("w") in order; `io` is the
// observer the code builds for rows that had no box when they were measured.
function lineFit() {
  const src = SRC.slice(SRC.indexOf("// line-fit:start"), SRC.indexOf("// line-fit:end"));
  assert.ok(src.length > 200, "the line-fit block is there");
  const log = [];
  const io = { watched: new Set(), fire: null };
  class FakeIO {
    constructor(cb) { io.fire = (rows) => cb(rows.map((target) => ({ target, isIntersecting: true }))); }
    observe(el) { io.watched.add(el); }
    unobserve(el) { io.watched.delete(el); }
  }
  const fns = new Function("IntersectionObserver", src + "\nreturn { lineStarts: lineStarts };")(FakeIO);
  const cell = (cls, rects, marked) => {
    const set = new Set(marked ? ["lst-ls"] : []);
    const me = {
      cls, set, rects,
      matches: (sel) => sel.split(",").some((s) => cls.includes(s.replace(/^td\./, ""))),
      getClientRects: () => {
        log.push("r");
        return me.rects.map(([top, left, width]) => ({ top, bottom: top + 24, left, right: left + width, width }));
      },
      classList: { toggle: (c, on) => { log.push("w"); if (on) set.add(c); else set.delete(c); } },
    };
    return me;
  };
  return { lineStarts: fns.lineStarts, cell, log, io };
}

test("line-fit reads every row's boxes before it writes one class", () => {
  const { lineStarts, cell, log } = lineFit();
  const mk = () => ({ children: [
    cell("lst-td-link lst-col-nombre", [[0, 0, 300]]),
    cell("lst-td-sub lst-col-centro", [[24, 0, 150]]),
    cell("lst-td-orden lst-col-orden", [[24, 160, 110]]),
  ] });
  const rows = [mk(), mk(), mk()];
  lineStarts(rows);
  assert.equal(log.join(""), "r".repeat(9) + "w".repeat(6));
  for (const r of rows) assert.deepEqual(r.children.map((c) => c.set.has("lst-ls")), [false, true, false]);
});

test("a row with no box when measured is measured again once it is shown", () => {
  const { lineStarts, cell, io } = lineFit();
  // filtered out: no boxes at all, and a mark left from an earlier, wider layout
  const hidden = { children: [
    cell("lst-td-link lst-col-nombre", []),
    cell("lst-td-sub lst-col-centro", [], false),
    cell("lst-td-orden lst-col-orden", [], true),
  ] };
  lineStarts([hidden]);
  assert.ok(io.watched.has(hidden), "the hidden row is watched");
  // the filter is lifted: the row is drawn, the center under the name
  hidden.children[0].rects = [[0, 0, 300]];
  hidden.children[1].rects = [[24, 0, 150]];
  hidden.children[2].rects = [[24, 160, 110]];
  io.fire([hidden]);
  assert.deepEqual(hidden.children.map((c) => c.set.has("lst-ls")), [false, true, false]);
  assert.equal(io.watched.has(hidden), false);
});

test("the window and the walk-in mode are two lines, no mark between them", () => {
  assert.match(SRC, /\.lst-open-note\{display:block;/);
  assert.doesNotMatch(SRC, /\.lst-open:has\(\+ \.lst-open-note\)::after/);
  assert.equal(L.openText("Mañana de 8 a 12", "sin turno, por llegada"),
    '<span class="lst-open">Mañana de 8 a 12</span><span class="lst-open-note"> sin turno, por llegada</span>');
});

test("the group's title and its note: no «·» in the markup", () => {
  const g = L.grupoConNota({ id: "de", primary: "Demanda espontánea" }, true);
  assert.doesNotMatch(L.grupoRow(g, 2), /·/);
});

test("«Turno en admisión de <centro>»: the desk's name links to its center page", () => {
  const p = { v: "Turno en admisión de CAPS Valeria del Mar", kind: "walkin", admision: true,
              admision_centro: "CAPS Valeria del Mar", admision_href: "/center/caps-valeria-del-mar" };
  assert.equal(L.admisionText(p),
    'Turno en admisión de <a href="/center/caps-valeria-del-mar">CAPS Valeria del Mar</a>');
  // both cells that print the phrase use it: «Próximo» and «Estado»
  // through the one fallback cell whenOrAsk (usability round 56, J1): the
  // definition and its one call of admisionText, whenOrAsk's definition and
  // the two cells' calls
  assert.equal(SRC.split("admisionText(p)").length - 1, 2);
  assert.match(SRC, /function whenOrAsk\(p\)[\s\S]{0,200}admisionText\(p\)/);
  assert.equal(SRC.split("whenOrAsk(p)").length - 1, 3);
  // English phrase: the name is found wherever the translation puts it
  assert.match(L.admisionText(Object.assign({}, p, { v: "Appointment at the CAPS Valeria del Mar front desk" })),
    /^Appointment at the <a [^>]+>CAPS Valeria del Mar<\/a> front desk$/);
  // no desk link, or a name the text does not carry: the plain cell
  assert.equal(L.admisionText(Object.assign({}, p, { admision_href: "" })), "");
  assert.equal(L.admisionText(Object.assign({}, p, { admision_centro: "Otro" })), "");
  assert.equal(L.admisionText({ v: "Sin turno", kind: "walkin" }), "");
  // escaped like every other cell
  assert.match(L.admisionText(Object.assign({}, p, { v: "<b>Turno en admisión de CAPS Valeria del Mar" })), /^&lt;b&gt;/);
});
