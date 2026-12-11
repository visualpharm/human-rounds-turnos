// scripts/smoke_listing_layout.mjs judges one appointment cell: «Más horarios»
// beside the button or under it (never over it) with its text inside its
// frame, the button (it carries the date) on one line.
import test from "node:test";
import assert from "node:assert/strict";
import { judge, judgePage, WIDTHS } from "../scripts/smoke_listing_layout.mjs";

const box = (top, bottom, left, right) => ({ top, bottom, left, right });

test("a cell laid out right passes", () => {
  assert.deepEqual(judge({
    time: box(100, 144, 72, 202), timeLines: 1,
    more: box(152, 196, 72, 197), moreScroll: 123, moreClient: 123,
  }), []);
});

test("«Más horarios» in the button's row passes (the product owner, 2026-11-16)", () => {
  assert.deepEqual(judge({
    time: box(100, 144, 16, 146), timeLines: 1,
    more: box(100, 144, 154, 277), moreScroll: 123, moreClient: 123,
  }), []);
});

test("the review's broken phone frame fails on all three counts", () => {
  // demo /center/sampleton-hospital at 390 as ui-expert captured it: the text
  // of «Más horarios» past its outline and the date on two lines (the date is
  // the button's own text now); here the link also lands over the button.
  const bad = judge({
    time: box(354, 398, 72, 296), timeLines: 2,
    more: box(354, 398, 283, 373), moreScroll: 123, moreClient: 88,
  });
  assert.equal(bad.length, 3);
  assert.match(bad.join(" "), /lineas/);
  assert.match(bad.join(" "), /se sale/);
  assert.match(bad.join(" "), /pisa/);
});

test("a button that breaks its own label fails", () => {
  assert.equal(judge({ time: box(0, 80, 0, 100), timeLines: 2, more: null }).length, 1);
});

test("a page with no appointment cell passes only when every row is «Sin turnos»", () => {
  assert.deepEqual(judgePage({ cells: 0, rows: 3, closedRows: 3 }), []);
  assert.equal(judgePage({ cells: 0, rows: 0, closedRows: 0 }).length, 1, "no rows at all");
  assert.equal(judgePage({ cells: 0, rows: 3, closedRows: 1 }).length, 1, "rows that lost their cell");
  assert.deepEqual(judgePage({ cells: 2, rows: 3, closedRows: 1 }), []);
});

test("it measures the phone and the wide screen", () => {
  assert.deepEqual(WIDTHS, [390, 1440]);
});
