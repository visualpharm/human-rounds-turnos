// tests/usability-round27-hours.test.mjs — usability round 27, J9: a schedule
// with one published hour and no closing hour reads «Martes, a las 14:00».
// The hour phrase always follows the day and a comma in the weekly card, so it
// never starts with a capital, in any language.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as I18n from "../static/platform/i18n.mjs";
import * as H from "../static/platform/hours.mjs";
import * as S from "../static/platform/week.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const LANGS = ["es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"];

function loadCatalog(lang) {
  const dir = join(ROOT, "locales", lang);
  const catalog = {};
  for (const fname of readdirSync(dir).filter((f) => f.endsWith(".json") && !f.startsWith("_"))) {
    const rows = JSON.parse(readFileSync(join(dir, fname), "utf8"));
    for (const [k, v] of Object.entries(rows)) if (k !== "_comment") catalog[k] = v;
  }
  return catalog;
}

function withLang(lang, run) {
  I18n.setCatalog(loadCatalog(lang));
  const prevWindow = global.window;
  global.window = {
    document: {
      documentElement: { getAttribute: () => lang },
      readyState: "complete",
      querySelectorAll: () => [],
    },
  };
  try {
    return run();
  } finally {
    I18n.setCatalog({});
    global.window = prevWindow;
  }
}

function painted(horario) {
  const host = {
    getAttribute: (name) => (name === "data-horario" ? horario : ""),
    ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
    innerHTML: "",
  };
  assert.equal(S.render(host), true, horario);
  return host.innerHTML.replace(/<[^>]+>/g, "");
}

test("J9: one published hour follows the day in lowercase", () => {
  assert.deepEqual(S.bloques(H.parse("Martes a las 14 h")), [{ label: "Martes", horas: ["14:00"], solo: true }]);
  assert.equal(painted("Martes a las 14 h"), "Martes, a las 14:00");
  assert.equal(painted("Lunes a viernes a las 6:15 h"), "Lunes a viernes, a las 06:15");
});

test("J9: the same in every shipped language: no capital after the comma", () => {
  for (const lang of LANGS) {
    withLang(lang, () => {
      // the line is one phrase of the catalog (`date.day_at`): each language
      // places the day and the hour its own way, none writes the Spanish
      const line = painted("Martes a las 14 h");
      assert.ok(line.includes("14:00"), lang + ": " + line);
      assert.ok(line.includes(I18n.t("date.day.tue", null, "Martes")), lang + ": " + line);
      if (lang !== "es") assert.doesNotMatch(line, /a las|Martes/, lang + ": " + line);
      const m = line.match(/^(.+), (.+)$/);
      // German writes «Uhr» with a capital after the hour; the word that
      // follows the comma is what must not be one
      if (m) assert.equal(m[2].charAt(0), m[2].charAt(0).toLowerCase(), lang + ": " + line);
    });
  }
  withLang("en", () => assert.equal(painted("Martes a las 14 h"), "Tuesday, at 14:00"));
});

test("J9: the weekly card writes no hour phrase of its own with a capital", () => {
  const src = readFileSync(join(ROOT, "static/platform/week.mjs"), "utf8");
  assert.doesNotMatch(src, /date\.at_cap|"A las"/);
});
