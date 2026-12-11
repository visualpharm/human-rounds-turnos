/* usability-round27-review-rows.test.mjs — review of usability round 27, the
   two-line piece of a stacked row (a center with its unit under it).

   The rule that makes it a block took the comma only from the cell right
   after it (`+`): with a hidden or empty cell between them, the first piece
   that is shown after the block kept its comma at the start of its line. The
   older rule for a name with a line under it already says «the first shown
   piece after», with `~` and a filter; the block says it the same way.

   The block rule also reached a doctor's card (`tr.lst-row-av`), whose center
   and «Con orden» mark are one line by a rule of their own: a card is not a
   stacked sentence and keeps its layout.

   The chat panel's container mirror carries the same two rules.

   Run:  node --test tests/usability-round27-review-rows.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL(p, import.meta.url), "utf8");
const CSS = read("../static/platform/listing.css");
const CHAT = read("../static/platform/chat-widget.mjs");

const PIECE = "td:is(.lst-td-sub,.lst-col-centro):not(.lst-hide-sm):has(.lst-under)";
const TWO = ".lst-table tr:not(.lst-row-av) " + PIECE;
// a piece that is shown: the same filter the older rule uses
const SHOWN = ":is(td.lst-td-sub:not(.lst-hide-sm),td.lst-col-orden):not(:empty)";
const AFTER = TWO + " ~ :is(td.lst-td-sub,td.lst-col-orden):not(" + PIECE + " ~ " + SHOWN + " ~ td)::before";

for (const [name, src] of [["listing.css", CSS], ["chat-widget.mjs (its container mirror)", CHAT]]) {
  test(name + ": a two-line piece is a block only in a stacked sentence, never in a doctor's card", () => {
    assert.ok(src.includes(TWO + "{display:block!important;padding-right:0!important"), "the block rule, scoped");
    assert.ok(!src.includes(".lst-table tr " + PIECE), "no rule for the piece reaches tr.lst-row-av");
  });

  test(name + ": the first SHOWN piece after the block has no comma, whatever hidden cell stands between", () => {
    assert.ok(src.includes(AFTER + "{content:none!important"), "`~` with the visibility filter");
    assert.ok(!src.includes(PIECE + " + "), "not the adjacent cell only");
    assert.ok(src.includes(TWO + "::before,"), "the block itself opens a line: no comma before it");
  });

  test(name + ": an empty «Con orden» cell is not shown: under a block it would be an empty line", () => {
    // both rules weigh the same, so the one written last decides: «empty is
    // hidden» comes after «the mark is a piece of the line»
    const piece = src.lastIndexOf("td.lst-col-orden{display:inline-block");
    const empty = src.lastIndexOf(".lst-table tr td.lst-col-orden:empty,.lst-table tr td.lst-td-sub:empty{display:none");
    assert.notEqual(piece, -1);
    assert.notEqual(empty, -1);
    assert.ok(empty > piece, "«empty is hidden» is written after the inline-block rule");
  });
}

test("a doctor's card on a phone: the unit stands UNDER its center, not beside it", () => {
  // .lst-linkcell is a flex row (the avatar beside the name); the two-line
  // cell of a card is a block, as it is on a desktop
  assert.ok(CSS.includes(".lst-table tr.lst-row-av .lst-linkcell--two{display:block;}"));
});

test("a unit that is a link stands under its center too, on the home page as well", () => {
  // the home page says `a.stz-link{display:inline-block}`, heavier than
  // `.lst-under` alone: the linked unit stood beside the center's name
  const home = read("../templates/index.html");
  assert.ok(/a\.stz-link\{display:inline-block/.test(home), "the home page's own link rule");
  assert.ok(CSS.includes("a.stz-link.lst-under{display:block;}"));
});

test("the two sheets say the rules with the same selectors", () => {
  const only = (src) => src.split(PIECE).length - 1;
  assert.equal(only(CSS), only(CHAT));
});
