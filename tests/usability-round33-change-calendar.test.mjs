// Usability round 33, J3. «Cambiar día u hora» → «Otras fechas»: the calendar greyed every day but one, the
// greyed days did not answer, and the service page had just promised Friday the 11th. The line saying when
// the next days open sat a scroll away under the calendar. The calendar is the booking wizard's own (one
// render), so both now read the same: a full day says it is full and offers the waitlist where the wizard
// does, a day not yet released says when it opens — the day cell itself, when touched.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { css, gridHtml } from "../static/platform/calendar-grid.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const fill = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));
const T = (_k, vars, s) => fill(s, vars);
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
const SERVICE = read("app/modules/turnos/service.mjs") + "\n" + read("app/modules/turnos/service-logic.mjs");

function helpers() {
  const body = between(SERVICE, "function diasDelCalendario(", "function renderSlots(d) {");
  return new Function("T", "esc", body + "\nreturn { diasDelCalendario, diaGrisHtml };")(T, esc);
}

const FULL = { dia: "2031-03-07", estado: "lleno", texto: "El viernes 7 de marzo ya no tiene turnos libres." };
const OPENS = { dia: "2031-03-11", estado: "abre",
  texto: "Los turnos del martes 11 de marzo se habilitan el miércoles 5 de marzo, 08:00." };

test("each greyed day the server explains is a live day cell that says why", () => {
  const { diasDelCalendario } = helpers();
  const dias = diasDelCalendario(["2031-03-06"], [FULL, OPENS]);
  const html = gridHtml(dias, { dateAttr: "data-slot-date", disableMissing: true, today: "2031-03-04",
    fromToday: true, trimLeading: true });
  // the full day: its own class, its reason as title and as the accessible name, and it answers a tap
  assert.match(html, /class="medcal-dia medcal-lleno" data-slot-date="2031-03-07" title="El viernes 7 de marzo ya no tiene turnos libres\." aria-label="El viernes 7 de marzo ya no tiene turnos libres\.">7</);
  // the day past the window says when it opens, and the grid reaches it
  assert.match(html, /class="medcal-dia medcal-abre" data-slot-date="2031-03-11" title="Los turnos del martes 11 de marzo se habilitan el miércoles 5 de marzo, 08:00\." aria-label="[^"]+">11</);
  // the free day stays green, a day nobody works stays off
  assert.match(html, /class="medcal-dia medcal-libre" data-slot-date="2031-03-06" title="Hay turnos disponibles">6</);
  assert.match(html, /data-slot-date="2031-03-08" disabled>/);
});

test("a day the block offers is never greyed, whatever the server listed", () => {
  const { diasDelCalendario } = helpers();
  const dias = diasDelCalendario(["2031-03-07"], [FULL]);
  assert.deepEqual(dias.map((d) => d.className), ["medcal-libre"]);
});

test("a day not yet released is drawn apart from a day with no work", () => {
  const rule = (css.match(/\.medcal-abre\{([^}]*)\}/) || [])[1] || "";
  assert.match(rule, /dashed/, rule);
});

test("a full day before the turno being moved offers the turno's own waitlist", () => {
  const { diaGrisHtml } = helpers();
  const html = diaGrisHtml(FULL, "2031-03-14");
  assert.ok(html.includes("El viernes 7 de marzo ya no tiene turnos libres."), html);
  assert.match(html, /<div class="wz-calendar-wl" data-wl><\/div>/);
  // after the turno there is nothing to bring forward
  assert.doesNotMatch(diaGrisHtml(FULL, "2031-03-05"), /data-wl/);
});

test("a full day on a new booking says where the waitlist is offered", () => {
  const { diaGrisHtml } = helpers();
  const html = diaGrisHtml(FULL, "");
  assert.ok(html.includes("ya no tiene turnos libres."), html);
  assert.ok(html.includes("«Avisame si se libera un turno antes»"), html);
  assert.doesNotMatch(html, /data-wl/);
  // the quoted words are the checkbox's own label, so no language can drift from it
  const body = between(read("app/modules/turnos/service-logic.mjs"), "function diaGrisHtml(", "function telefonoDelTurno(");
  assert.match(body, /T\("account\.mine\.requests\.waitlist_toggle"/);
});

test("a day that opens later says when, and offers no waitlist", () => {
  const { diaGrisHtml } = helpers();
  const html = diaGrisHtml(OPENS, "2031-03-14");
  assert.ok(html.includes("se habilitan el miércoles 5 de marzo, 08:00."), html);
  assert.doesNotMatch(html, /data-wl|Avisame/);
});

test("the touched day answers inside the calendar, and the change mounts the waitlist of its turno", () => {
  const handler = between(SERVICE, 'var day = e.target.closest("[data-slot-date]");', "var b = e.target.closest(\"[data-slot]\")");
  assert.match(handler, /mostrarDiaGris\(/);
  const mostrar = between(SERVICE, "function mostrarDiaGris(", "function renderSlots(d) {");
  assert.match(mostrar, /waitlistToggle\(/);
  assert.match(mostrar, /CAMBIO/);
  // one render of the calendar for both screens, fed by the one helper
  assert.equal((SERVICE.match(/Cal\.gridHtml\(/g) || []).length, 1);
  assert.match(SERVICE, /Cal\.gridHtml\(diasDelCalendario\(allDays, /);
  assert.match(SERVICE, /class="wz-calendar-dia" role="status"/);
});

test("the sentences are in the Spanish and English catalogs", () => {
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(read("locales/" + lang + "/service.json"));
    for (const key of ["service.slots.day_full", "service.slots.day_full_waitlist"]) {
      assert.ok(cat[key], lang + " " + key);
    }
    assert.ok(cat["service.slots.day_full"].includes("{day}"), lang);
    assert.ok(cat["service.slots.day_full_waitlist"].includes("«{label}»"), lang);
  }
});
