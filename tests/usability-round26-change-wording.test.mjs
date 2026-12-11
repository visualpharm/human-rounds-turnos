/* usability-round26-change-wording.test.mjs — moving a turno has ONE name
   (usability study 2026-12-02, round 26, J6).

   Mis turnos said «Cambiar día», the confirmation card «Cambiar fecha y
   horario», the screen «Elegí el nuevo día», and a patient who only wanted
   another hour of the same day did not know which one was hers. Every place
   that names the action says «Cambiar día u hora», and the screen it opens
   «Elegí el nuevo día y horario» — in Spanish and in English, in the
   catalogs and in the fallbacks the code carries.

   Run:  node --test tests/usability-round26-change-wording.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const root = new URL("../", import.meta.url);
const read = (p) => readFileSync(new URL(p, root), "utf8");
const json = (p) => JSON.parse(read(p));

// every key whose text IS the name of the action: [catalog, key]
const LABELS = [
  ["locales/%/account.mine.json", "account.mine.requests.change_day"],        // Mis turnos, on each turno
  ["locales/%/service.json", "service.slots.limit_change_day"],               // the notice of a turno already held
  ["locales/%/service.json", "service.common.change_datetime"],               // next to the date on Confirmá
  ["app/modules/turnos/locales/%/booking.json", "booking.error.active_limit_change_day"], // the refusal's button
  ["locales/%/mail.json", "mail.link.change_day"],                            // the confirmation e-mail
];
// sentences that quote the name
const QUOTES = [
  ["app/modules/turnos/locales/%/booking.json", "booking.error.active_limit_detail_one"],
  ["app/modules/turnos/locales/%/booking.json", "booking.error.active_limit_detail_many"],
];
const TITLE = ["locales/%/page.json", "page.wizard.change_pick"];
const NAME = { es: "Cambiar día u hora", en: "Change day or time" };
const SCREEN = { es: "Elegí el nuevo día y horario", en: "Pick the new day and time" };

for (const lang of ["es", "en"]) {
  test("every place names the move of a turno the same way (" + lang + ")", () => {
    const said = LABELS.map(([f, k]) => [k, json(f.replace("%", lang))[k]]);
    for (const [k, v] of said) assert.equal(v, NAME[lang], k);
    assert.equal(new Set(said.map((x) => x[1])).size, 1, JSON.stringify(said));
    for (const [f, k] of QUOTES) {
      const v = json(f.replace("%", lang))[k];
      assert.ok(v.includes("«" + NAME[lang] + "»"), k + ": " + v);
    }
    assert.equal(json(TITLE[0].replace("%", lang))[TITLE[1]], SCREEN[lang]);
  });

  test("no patient catalog still says the old names (" + lang + ")", () => {
    const old = lang === "es"
      ? [/Cambiar d[ií]a(?! u hora)/, /Cambiar fecha y horario/, /Eleg[ií] el nuevo d[ií]a(?! y horario)/]
      : [/Change day(?! or time)/, /Change date and time/, /Pick the new day(?! and time)/];
    const dirs = ["locales/" + lang + "/", "app/modules/turnos/locales/" + lang + "/",
                  "app/modules/chat/locales/" + lang + "/", "app/modules/intake/locales/" + lang + "/"];
    for (const d of dirs) {
      let files = [];
      try { files = readdirSync(new URL(d, root)); } catch (_e) { continue; }
      for (const f of files.filter((x) => x.endsWith(".json") && !x.startsWith("admin"))) {
        const cat = json(d + f);
        for (const k of Object.keys(cat)) {
          if (typeof cat[k] !== "string") continue;
          for (const re of old) assert.doesNotMatch(cat[k], re, d + f + " " + k);
        }
      }
    }
  });
}

test("the fallbacks in the code are the Spanish of the catalog", () => {
  const card = read("static/platform/appointment-card.mjs");
  const service = read("app/modules/turnos/service.mjs") + "\n" + read("app/modules/turnos/service-logic.mjs");
  const create = read("app/modules/turnos/booking_create.py");
  const send = read("app/notifications/send.py");
  const page = read("app/patient_web/site_page_service.py");
  assert.ok(card.includes('T("account.mine.requests.change_day", null, "' + NAME.es + '")'));
  assert.equal(service.split('T("service.slots.limit_change_day", null, "' + NAME.es + '")').length - 1, 2);
  assert.ok(service.includes('T("service.common.change_datetime", null, "' + NAME.es + '")'));
  assert.ok(service.includes('T("page.wizard.change_pick", null, "' + SCREEN.es + '")'));
  assert.ok(create.includes('i18n.t_or("booking.error.active_limit_change_day", "' + NAME.es + '", i18n.active())'));
  assert.equal(create.split("«" + NAME.es + "»").length - 1 >= 2, true);
  assert.ok(send.includes('i18n.t_or("mail.link.change_day", "' + NAME.es + '", lang)'));
  assert.ok(page.includes('i18n.t_or("page.wizard.change_pick", "' + SCREEN.es + '", i18n.active())'));
  // no string of the code still shows an old name to a patient
  for (const [name, src] of [["appointment-card", card], ["service", service], ["booking_create", create], ["send", send], ["site_page_service", page]]) {
    const strings = src.split("\n").filter((l) => !/^\s*(\/\/|#|\*|\/\*)/.test(l)).join("\n");
    assert.doesNotMatch(strings, /"Cambiar d[ií]a"|tocá «Cambiar d[ií]a»|"Cambiar fecha y horario"|"Eleg[ií] el nuevo d[ií]a"/, name);
  }
  // What's new names the button as Mis turnos shows it
  assert.ok(read("app/patient_web/site_news_items.py").includes("cada turno tiene <b>" + NAME.es + "</b>"));
});
