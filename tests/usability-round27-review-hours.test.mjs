// tests/usability-round27-review-hours.test.mjs — review of usability round 27:
// the weekly card's «Martes, a las 14:00» is ONE catalog phrase with its day
// and its hour as placeholders (`date.day_at`), so a language that puts the
// hour first, or has no word between them, moves the pieces. The card used to
// glue the translated «a las» to the hour. The server says the same line from
// the same key (tests/test_usability_round27_review.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as I18n from "../static/platform/i18n.mjs";
import * as H from "../static/platform/hours.mjs";
import * as S from "../static/platform/week.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

function painted(horario, catalog) {
  const host = {
    getAttribute: (name) => (name === "data-horario" ? horario : ""),
    ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
    innerHTML: "",
  };
  I18n.setCatalog(catalog || {});
  try {
    assert.equal(S.render(host), true, horario);
  } finally {
    I18n.setCatalog({});
  }
  return host.innerHTML.replace(/<\/div>/g, "\n").replace(/<[^>]+>/g, "").trim();
}

test("the day and its one hour are one phrase of the catalog", () => {
  assert.equal(painted("Martes a las 14 h"), "Martes, a las 14:00");
  // a language that says the hour first moves both pieces
  assert.equal(painted("Martes a las 14 h", { "date.day_at": "{time} — {day}" }), "14:00 — Martes");
  // who the opening is for stays next to its hour
  assert.equal(painted("Lunes de 8Hs (odontopediatría)", { "date.day_at": "{time} — {day}" }),
    "08:00 (odontopediatría) — Lunes");
});

test("the phrase keeps the day and the hour in their own spans, and escapes the catalog's text", () => {
  const host = {
    getAttribute: (name) => (name === "data-horario" ? "Martes a las 14 h" : ""),
    ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
    innerHTML: "",
  };
  I18n.setCatalog({ "date.day_at": "{day} <b> {time}" });
  try { S.render(host); } finally { I18n.setCatalog({}); }
  assert.match(host.innerHTML, /<span class="sem-d">Martes<\/span> &lt;b&gt; <span class="sem-h">14:00<\/span>/);
});

test("a block says whether it is one hour with no closing time, and its hour is bare", () => {
  assert.deepEqual(S.bloques(H.parse("Martes a las 14 h")), [{ label: "Martes", horas: ["14:00"], solo: true }]);
  assert.deepEqual(S.bloques(H.parse("Martes de 8 a 12 h")), [{ label: "Martes", horas: ["de 8 a 12"] }]);
  assert.deepEqual(S.bloques(H.parse("Martes 8 y 16 h")), [{ label: "Martes", horas: ["08:00", "16:00"] }]);
});

test("a week of both kinds: each line in its own shape", () => {
  assert.equal(painted("Martes de 8 a 12 h y jueves 14Hs"), "Martes, de 8 a 12\nJueves, a las 14:00");
});

test("the card glues no translated word to an hour, and the capital twin of the word is gone", () => {
  const src = readFileSync(join(ROOT, "static/platform/week.mjs"), "utf8");
  assert.doesNotMatch(src, /"date\.at"|date\.at_cap/);
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(readFileSync(join(ROOT, "locales", lang, "date.json"), "utf8"));
    assert.ok(!("date.at_cap" in cat), lang);
    assert.match(cat["date.day_at"], /\{day\}.*\{time\}|\{time\}.*\{day\}/, lang);
  }
});
