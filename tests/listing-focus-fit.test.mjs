/* listing-focus-fit.test.mjs — two fixes to the public lists (the product
   owner's hub, 2026-11-16):
   1. One keyboard focus ring for every public list, the chat's copy
      included: 2px in the accent, 2px off the control, never cut. A phone
      row clips sideways (the hanging «·» of listing-line-dots), so it keeps
      4px of room for the ring; the list box takes it back with a -4px
      margin, so no row is wider than its box.
   2. Desktop: a place column (Área, Centro) takes its longest name on one
      line while the table fits, and the service's name keeps a floor, so
      «Traumatología / y kinesiología» no longer breaks with room to spare.
   The keyboard walk and the widths on a real page are in
   tests/e2e/listing-long-name-fit.spec.mjs.

   Run:  node --test tests/listing-focus-fit.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const JS = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
const CSS = readFileSync(new URL("../static/platform/listing.css", import.meta.url), "utf8");
const SRC = JS + "\n" + CSS;
const CHAT = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");
const LABS = readFileSync(new URL("../static/platform/account-labs.mjs", import.meta.url), "utf8");

const FOCUS = ".lst-table :is(a,button,summary):focus-visible,.lst-poplink:focus-visible{outline:2px solid var(--accent);outline-offset:2px;}";

function block(src, head) {
  const i = src.indexOf(head + "{");
  assert.ok(i >= 0, head + " block exists");
  let depth = 0;
  for (let j = src.indexOf("{", i); j < src.length; j++) {
    if (src[j] === "{") depth++;
    else if (src[j] === "}" && --depth === 0) return src.slice(i, j + 1);
  }
  assert.fail(head + " block closes");
}

test("one focus ring for every control in a list row and the popover's links, outside any media query", () => {
  assert.ok(CSS.includes(FOCUS), "the shared rule");
  // not inside an @media block: every width, and the chat's page too
  for (const head of ["@media(max-width:900px)", "@media(min-width:1121px)"]) {
    assert.ok(!block(SRC, head).includes(FOCUS), "not only in " + head);
  }
  // nobody else in the engine or its chat copy turns it off (the filter
  // select above the list shows focus with its border, not in a row)
  for (const src of [SRC, CHAT]) assert.doesNotMatch(src, /lst-(?!select)[a-z-]+:focus(-visible)?\{outline:none/);
});

test("phone row: 4px of room on each side, taken back by the list box — the text stays on the column's edge", () => {
  const phone = block(SRC, "@media(max-width:900px)");
  // the margin is the list box's, not the row's: a row wider than its box
  // made the box 4px wider than it shows (scrollable where it is `auto`)
  assert.ok(phone.includes('.lst-scroll{overflow-x:visible;margin:0 -4px;}'));
  assert.ok(phone.includes('.lst-table tr{padding:14px calc(var(--lst-row-pad-x,0px) + 4px);border-bottom:'));
  assert.doesNotMatch(phone, /\.lst-table tr\{[^}]*margin:0 -4px/);
  assert.ok(phone.includes('.lst-table tr.lst-row-av{padding-left:calc(var(--lst-row-pad-x,0px) + 4px);}'));
  assert.ok(phone.includes("tr.lst-grp{padding:22px calc(var(--lst-row-pad-x,0px) + 4px) 6px;}"));
  assert.ok(phone.includes("tr:not(.lst-grp){padding:11px calc(var(--lst-row-pad-x,0px) + 4px);}"));
});

test("chat's container mirror carries the same room", () => {
  assert.ok(CHAT.includes(".lst-scroll{overflow-x:visible;margin:0 -4px}"));
  // the same calc as the engine: a list that sets --lst-row-pad-x (the lab
  // table) keeps its inset when the chat's container query restacks it
  assert.ok(CHAT.includes(".lst-table tr{padding:14px calc(var(--lst-row-pad-x,0px) + 4px);border-bottom:1px solid var(--border-soft)}"));
  assert.ok(CHAT.includes(".lst-table tr.lst-row-av{padding-left:calc(var(--lst-row-pad-x,0px) + 4px)}"));
  assert.doesNotMatch(CHAT, /\.lst-table tr\{padding:14px 0;/);
});

test("the room holds the whole ring; no mark hangs left of a piece any more", () => {
  const ring = 2 + 2; // outline-width + outline-offset of FOCUS
  const room = 4;
  assert.ok(room >= ring, "the ring fits in the row's padding");
  // 2026-12-01: the «·» hung 20px left of its piece left with the dots
  assert.ok(!CSS.includes("margin-left:-20px;text-align:center"));
});

test("lab table: a real table inside its report group, text on the group's inset", () => {
  // the table no longer bleeds with negative margins: the group (.lr-report)
  // owns the frame and --lr-pad is the one inset for head, rows and notes
  assert.doesNotMatch(LABS, /\.lr-report-table\{margin:0 -/);
  assert.ok(LABS.includes(".lr-report-table .lst-table :is(th,td):first-child{padding-left:var(--lr-pad);"));
  assert.ok(LABS.includes(".lr-report-table .lst-note,.lr-report-table .lst-empty{margin-left:var(--lr-pad);margin-right:var(--lr-pad);}"));
});

test("desktop: a place column on one line only through lst-nw-<col>, with the name's floor", () => {
  const desk = block(SRC, "@media(min-width:1121px)");
  for (const c of ["area", "centro", "lugar"]) {
    assert.ok(desk.includes(".lst-table.lst-nw-" + c + " tbody td.lst-col-" + c), c + " nowrap rule");
  }
  assert.ok(desk.includes("{white-space:nowrap;}"));
  assert.ok(desk.includes(".lst-table:is(.lst-nw-area,.lst-nw-centro,.lst-nw-lugar):not(:has(.lst-linkcell--av)) td.lst-col-nombre{min-width:12em;}"));
  // the doctor table keeps its own 13em floor
  assert.ok(desk.includes(".lst-table:has(.lst-linkcell--av) td.lst-col-nombre{min-width:13em;}"));
  // and nothing outside the desktop block sets the class's rules
  const rest = CSS.replace(desk, "");
  assert.doesNotMatch(rest, /\.lst-nw-(area|centro|lugar)[^{]*\{white-space/);
});

test("fitPlaces: column by column, kept only while the table fits and no row grows", () => {
  const i = SRC.indexOf("function fitPlaces()");
  assert.ok(i >= 0);
  const outer = SRC.slice(i, SRC.indexOf("\n    }\n", i));
  // the decision is the one top-level function the server also runs before the first paint
  assert.ok(outer.includes("fitPlaceCols(tbl);"));
  const start = SRC.indexOf("// <fit-place-cols>");
  const body = SRC.slice(start, SRC.indexOf("// </fit-place-cols>"));
  assert.ok(start >= 0 && start < SRC.indexOf("var METRICS"), "top level: no state of the module");
  assert.ok(body.includes('var cols = ["area", "centro", "lugar"];'));
  assert.ok(body.includes('window.matchMedia("(min-width:1121px)").matches'));
  // a stacked list (beside the open chat at a desktop window) wraps as before
  assert.ok(body.includes('getComputedStyle(tbl).display !== "table"'));
  assert.ok(body.includes("box.scrollWidth > box.clientWidth + 1"));
  // a place's line never won by wrapping a neighbour (the time cell)
  assert.ok(body.includes('tbl.querySelectorAll("tbody td:not(.lst-col-area):not(.lst-col-centro):not(.lst-col-lugar)")'));
  assert.ok(body.includes("return h > base[i] + 1;"));
  assert.ok(body.includes("if (grew || box.scrollWidth > box.clientWidth + 1) tbl.classList.remove(\"lst-nw-\" + c);"));
  assert.ok(body.includes('cols.forEach(function (c) { tbl.classList.remove("lst-nw-" + c); });'));
});

// The defect (pk4-fit-flake, 2026-11-18): the server guessed the one-line class from the
// names' length; whenever the time cell named a later day «Más horarios» wrapped and the
// module dropped the class after the first paint (rows 121 → 80px at 1280, every evening).
test("fitPlaceCols runs as a classic script on its own, the way the server inlines it", () => {
  const start = SRC.indexOf("// <fit-place-cols>");
  const fn = SRC.slice(SRC.indexOf("\n", start) + 1, SRC.indexOf("// </fit-place-cols>"));
  // DOM only: compiles and runs outside the module, with nothing of it in scope
  const run = (desktop, layout) => new Function("window", "document", "getComputedStyle",
    fn + "\nreturn fitPlaceCols;")(
    { matchMedia: () => ({ matches: desktop }) },
    { createRange: () => { let td; return { selectNodeContents(n) { td = n; }, getBoundingClientRect: () => ({ height: layout.height(td) }) }; } },
    () => ({ display: "table" }));
  // a table whose cells answer from the classes on it: the time cell wraps when
  // the centre column is on one line, the table spills with the area's on one line
  const table = (classes) => {
    const time = { name: "proximo" };
    return {
      classes,
      classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c) },
      querySelector: () => ({}),
      querySelectorAll: () => [time],
      parentNode: { get scrollWidth() { return classes.has("lst-nw-area") && classes.has("lst-nw-lugar") ? 1200 : 1000; }, clientWidth: 1072 },
      layout: { height: () => (classes.has("lst-nw-centro") ? 44 : 22) },
    };
  };
  const phone = table(new Set(["lst-table", "lst-nw-centro"]));
  run(false, phone.layout)(phone);
  // a phone: the server's guess is cleared, the CSS for it is desktop-only anyway
  assert.deepEqual([...phone.classes], ["lst-table"]);
  const desk = table(new Set(["lst-table", "lst-nw-centro"]));
  run(true, desk.layout)(desk);
  // area kept (fits), centro dropped (the time cell grew), lugar dropped (the table spilled)
  assert.deepEqual([...desk.classes], ["lst-table", "lst-nw-area"]);
  // a section of a grouped area page keeps fixed widths: no one-line class is added
  const sec = table(new Set(["lst-table", "lst-table--sec"]));
  run(true, sec.layout)(sec);
  assert.deepEqual([...sec.classes], ["lst-table", "lst-table--sec"]);
  // the inline runner's sheet check is the module's own
  assert.match(fn, /function cssReady\(link\)/);
});

// The defect (2026-11-17, 19:11): /d/trauma-kine at 1280 in the evening — the server drew
// the table with 13px gutters («Más horarios» under the button, rows 121px), fitPlaces'
// second try added `lst-nw-tight` (10px) and the rows fell to 73px after the first paint.
test("desktop gutters are every table's own 10px, never a class measured after the first paint", () => {
  const desk = block(CSS, "@media(min-width:1121px)");
  assert.ok(desk.includes(".lst-table td{padding:14px 10px;}"));
  // the column headers with them; a group's header row (tbody th) keeps its inset
  assert.ok(desk.includes(".lst-table thead th{padding-left:10px;padding-right:10px;}"));
  assert.doesNotMatch(SRC, /lst-nw-tight/);
  assert.doesNotMatch(SRC, /"tight"/);
  // the doctor table needs no rule of its own for them any more
  assert.ok(!desk.includes(".lst-table:has(.lst-linkcell--av) td{padding-left:10px;padding-right:10px;}"));
});

// The defect (pk4, 2026-11-17): a client render on a page without the sheet measured
// the browser's default table before listing.css landed, kept lst-nw-centro, and the
// styled table then spilled 300–500px past its box with nothing measuring again.
test("fitPlaces measures the styled table and never keeps a one-line class on a table past its box", () => {
  const i = SRC.indexOf("function fitPlaces()");
  const body = SRC.slice(i, SRC.indexOf("\n    }\n", i));
  // waits for the listing sheet, measured again when it loads (or fails)
  assert.ok(body.indexOf("if (whenListingCss(cssLanded)) return;") >= 0);
  assert.ok(body.indexOf("whenListingCss(") < body.indexOf("placesW = w;"), "a deferred measure leaves the width unmeasured");
  const landed = SRC.slice(SRC.indexOf("function cssLanded()"), SRC.indexOf("function fitPlaces()"));
  for (const fit of ["fitSelects();", "fitSort();", "fitPlacesSoon(true);"]) assert.ok(landed.includes(fit), fit);
  const w = SRC.indexOf("function whenListingCss(then)");
  assert.ok(w >= 0);
  const wait = SRC.slice(w, SRC.indexOf("\n  }\n", w));
  // one pair of listeners per link; a link that failed before anyone listened
  // is waited for CSS_WAIT_MS, never forever
  assert.ok(wait.includes("if (!l.__lstWait) listenCss(l);"));
  assert.ok(wait.includes("if (l.__lstWait.indexOf(then) < 0) l.__lstWait.push(then);"));
  const listen = SRC.slice(SRC.indexOf("function listenCss(link)"), w);
  assert.ok(listen.includes('link.addEventListener("load", settle, { once: true });'));
  assert.ok(listen.includes('link.addEventListener("error", settle, { once: true });'));
  assert.ok(listen.includes("timer = setTimeout(giveUp, CSS_WAIT_MS);"));
  // a load after the cap has the lists measured on the default styles measure again,
  // a list that asked after the cap too
  assert.ok(listen.includes("link.__lstLate = fns.slice();"));
  assert.ok(listen.includes("run(fns || (cssReady(link) ? late : null));"));
  assert.ok(wait.includes("if (l.__lstLate.indexOf(then) < 0) l.__lstLate.push(then);"));
  // a failed link is remembered: the document is not asked again
  assert.ok(wait.includes("if (l.__lstSettled || cssReady(l)) continue;"));
  assert.ok(wait.includes("cssIn = links.length > 0 && !late;"));
  // Firefox sets link.sheet before the load; its cssRules throw until then
  const ready = SRC.slice(SRC.indexOf("function cssReady(link)"), SRC.indexOf("function listenCss(link)"));
  assert.ok(ready.includes('try { return !!sheet.cssRules; } catch (e) { return !!e && e.name === "SecurityError"; }'));
  // the table's own width: a class on a table wider than its box measures again
  const ro = SRC.indexOf("var placesRO =");
  const watch = SRC.slice(ro, SRC.indexOf("function watchPlaces(tbl)", ro));
  assert.ok(watch.includes("if (!tbl || !/\\blst-nw-/.test(tbl.className)) return;"));
  assert.ok(watch.includes("if (box && box.scrollWidth > box.clientWidth + 1) fitPlacesSoon(true);"));
  assert.ok(body.includes("watchPlaces(tbl);"));
});

test("fitPlaces runs on the next frame, never inside the ResizeObserver delivery", () => {
  const i = SRC.indexOf("function fitPlacesSoon(force)");
  assert.ok(i >= 0);
  const body = SRC.slice(i, SRC.indexOf("\n    }\n", i));
  assert.ok(body.includes("if (placesFrame) return;"), "one measure per frame");
  assert.ok(body.includes("window.requestAnimationFrame"));
  assert.ok(SRC.includes("new ResizeObserver(function () { fitPlacesSoon(false); }).observe(slot);"));
  assert.doesNotMatch(SRC, /ResizeObserver\(function \(\) \{ fitPlaces\(/);
  // crossing the desktop breakpoint measures again even at the same box width
  assert.ok(SRC.includes('deskQuery.addEventListener("change", function () { fitPlacesSoon(true); });'));
  // every render measures again
  const r = SRC.indexOf("function render()");
  assert.ok(SRC.slice(r, SRC.indexOf("\n    }\n", r)).includes("fitPlacesSoon(true);"));
});

// The wait itself, run on fake links: a sheet past the cap measures every list once
// more when it loads, a list that asked after the cap included (code review, 2026-11-17).
function cssWait() {
  const start = JS.indexOf("  var CSS_WAIT_MS = 3000;");
  const w = JS.indexOf("function whenListingCss(then)");
  assert.ok(start >= 0 && w > start);
  // cssReady is top-level since it is shared with the server's inline fit (2026-11-18).
  const ready = JS.slice(JS.indexOf("function cssReady(link)"), JS.indexOf("// </fit-place-cols>"));
  assert.ok(ready.startsWith("function cssReady(link)"));
  const code = ready + JS.slice(start, JS.indexOf("\n  }\n", w) + 4);
  const timers = [];
  const links = [];
  const document = { querySelectorAll: () => links };
  const setTimeout = (fn) => { timers.push(fn); return timers.length; };
  const clearTimeout = () => {};
  const api = new Function("document", "setTimeout", "clearTimeout", code + "\nreturn whenListingCss;")(document, setTimeout, clearTimeout);
  const link = () => {
    const on = {};
    const l = { sheet: null, addEventListener: (ev, fn) => { on[ev] = fn; } };
    l.load = () => { l.sheet = { cssRules: [] }; on.load(); };
    l.fail = () => on.error();
    links.push(l);
    return l;
  };
  return { whenListingCss: api, timers, link };
}

test("a listing sheet past the cap measures again on load, the lists that asked late too", () => {
  const { whenListingCss, timers, link } = cssWait();
  const l = link();
  const calls = [];
  const a = () => calls.push("a"), b = () => calls.push("b");
  assert.equal(whenListingCss(a), true, "waits while the sheet is on its way");
  assert.equal(whenListingCss(a), true);
  assert.equal(timers.length, 1, "one timer per link");
  timers[0]();
  assert.deepEqual(calls, ["a"], "the cap measures on the default styles");
  assert.equal(whenListingCss(b), false, "after the cap a list measures at once");
  l.load();
  assert.deepEqual(calls, ["a", "a", "b"], "the late load measures both again");
  assert.equal(whenListingCss(a), false);
  assert.deepEqual(calls, ["a", "a", "b"]);
});

test("a listing sheet that fails is not waited for again, nor measured again", () => {
  const { whenListingCss, timers, link } = cssWait();
  const l = link();
  const calls = [];
  const a = () => calls.push("a");
  assert.equal(whenListingCss(a), true);
  l.fail();
  assert.deepEqual(calls, ["a"]);
  timers.length = 0;
  assert.equal(whenListingCss(a), false);
  assert.equal(timers.length, 0, "a failed link is remembered");
  assert.deepEqual(calls, ["a"]);
});
