// tests/short-date-cjk.test.mjs — the short date (dates.mjs corta / cortaSemana /
// cortaFija) in every shipped language. tests/fixtures/short-date.json is shared
// with tests/test_short_date_parity.py (site_schedule._short_date and the panel's
// day row): both twins write every case exactly the same.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as I18n from "../static/platform/i18n.mjs";
const F = await import("../static/platform/dates.mjs");

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const FIXTURE = JSON.parse(readFileSync(join(ROOT, "tests", "fixtures", "short-date.json"), "utf8"));
const NOW = new Date(FIXTURE.hoy + "T11:00:00-03:00");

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
  const catalog = loadCatalog(lang);
  const prevWindow = global.window;
  I18n.setCatalog(catalog);
  global.window = { document: { documentElement: { getAttribute: () => lang } } };
  try {
    return run(catalog);
  } finally {
    I18n.setCatalog({});
    global.window = prevWindow;
  }
}

function shortDate(c) {
  if (c.kind === "corta") return F.corta(c.dia, c.hora, NOW);
  if (c.kind === "semana") return F.cortaSemana(c.dia, c.hora, NOW);
  return F.cortaFija(c.dia, NOW);
}

test("every fixture case, every language", () => {
  for (const c of FIXTURE.cases) {
    withLang(c.lang, () => assert.equal(shortDate(c), c.out, JSON.stringify(c)));
  }
});

test("ja and zh: the order and shape Intl.DateTimeFormat gives", () => {
  const at = (iso) => new Date(iso + "T12:00:00-03:00");
  const intl = (lang, opts, iso) => new Intl.DateTimeFormat(lang, { timeZone: "America/Argentina/Buenos_Aires", ...opts }).format(at(iso));
  const hm = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
  for (const lang of ["ja", "zh"]) {
    withLang(lang, () => {
      assert.equal(F.cortaFija("2026-11-24", NOW), intl(lang, { weekday: "short", month: "short", day: "numeric" }, "2026-11-24"));
      assert.equal(F.cortaFija("2027-01-05", NOW), intl(lang, { weekday: "short", year: "numeric", month: "short", day: "numeric" }, "2027-01-05"));
      assert.equal(F.cortaSemana("2026-11-18", "", NOW), intl(lang, { weekday: "short", day: "numeric" }, "2026-11-18"));
      assert.equal(F.cortaSinDia("2026-11-24", NOW), intl(lang, { month: "short", day: "numeric" }, "2026-11-24"));
      assert.equal(F.cortaSinDia("2027-01-05", NOW), intl(lang, { year: "numeric", month: "short", day: "numeric" }, "2027-01-05"));
      assert.equal(F.corta("2026-11-24", "12:00", NOW), intl(lang, { weekday: "short", month: "short", day: "numeric", ...hm }, "2026-11-24"));
    });
  }
});

test("the other languages keep «weekday n month», unmoved", () => {
  const KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];
  for (const lang of ["es", "en", "pt", "fr", "it", "de", "ru", "uk"]) {
    withLang(lang, (cat) => {
      const day = (iso) => cat["date.day_short." + KEYS[new Date(iso + "T12:00:00").getDay()]];
      assert.equal(F.corta("2026-11-24", "17:00", NOW), `${day("2026-11-24")} 24 ${cat["date.month.11"]}, 17:00`, lang);
      assert.equal(F.cortaFija("2027-01-05", NOW), `${day("2027-01-05")} 5 ${cat["date.month.1"]} 2027`, lang);
      assert.equal(F.cortaSemana("2026-11-18", "08:00", NOW), `${day("2026-11-18")} 18, 08:00`, lang);
      assert.equal(F.cortaSinDia("2027-01-05", NOW), `5 ${cat["date.month.1"]} 2027`, lang);
    });
  }
});

test("a list row says «today» bare in ja too: the space before the hour still marks it", async () => {
  const L = await import("../static/platform/listing.mjs");
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Argentina/Buenos_Aires" }).format(new Date());
  withLang("ja", (cat) => {
    // an article in the catalog must not wrap «今日» (es would say «el vie 20»)
    I18n.setCatalog({ ...cat, "date.article": "X", "date.weekday_with_article": "X {day}" });
    assert.equal(L.fechaCorta(today, "08:00"), `${cat["listing.book_verb"] || "Sacar"} ${cat["date.today"]} 08:00`);
  });
});

test("ja without its catalog (a page with no catalog) keeps the Spanish pieces in their order", () => {
  const prevWindow = global.window;
  global.window = { document: { documentElement: { getAttribute: () => "ja" } } };
  try {
    assert.equal(F.corta("2026-11-24", "17:00", NOW), "Mar 24 nov, 17:00");
  } finally {
    global.window = prevWindow;
  }
});
