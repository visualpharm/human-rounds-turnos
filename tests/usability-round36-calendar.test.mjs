/* usability-round36-calendar.test.mjs — usability round 36, J10 (c1): the
   booking calendar of Ginecología explained every grey day up to a week past
   its window («se habilitan el …», round 33) and then drew the rest of
   January as disabled days that said nothing when tapped (Wed 13 Jan and
   later). The calendar now ends on the last day it can explain: no day is
   drawn past it. One render for the booking calendar and «Cambiar día u
   hora» (service.mjs draws both), so the change calendar ends there too.

   Run:  node --test tests/usability-round36-calendar.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { gridHtml } from "../static/platform/calendar-grid.mjs";

const SERVICE = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");

// The c1 shape: free days in December, a full day, and days past the window
// that say when they open, the last one on Monday 11 January.
const DIAS = [
  { dia: "2026-12-15", className: "medcal-libre", title: "Hay turnos disponibles" },
  { dia: "2026-12-22", className: "medcal-lleno", title: "El martes 22 de diciembre ya no tiene turnos libres.", label: "x" },
  { dia: "2027-01-05", className: "medcal-abre", title: "Los turnos del martes 5 de enero se habilitan …", label: "x" },
  { dia: "2027-01-11", className: "medcal-abre", title: "Los turnos del lunes 11 de enero se habilitan …", label: "x" },
];
const OPTS = { dateAttr: "data-slot-date", disableMissing: true, today: "2026-12-04", fromToday: true,
  trimLeading: true, trimTrailing: true };

test("J10: the calendar ends on the last day it can explain", () => {
  const html = gridHtml(DIAS, OPTS);
  assert.match(html, /data-slot-date="2027-01-11"/);
  // nothing after the last explained day: the silent Wed 13 Jan of c1 is not drawn
  for (const dia of ["2027-01-12", "2027-01-13", "2027-01-20", "2027-01-31"]) {
    assert.doesNotMatch(html, new RegExp('data-slot-date="' + dia + '"'), dia);
  }
  // a day nobody works between two explained days stays as it was
  assert.match(html, /data-slot-date="2027-01-06" disabled>/);
});

test("J10: the booking and the change calendars ask for that end", () => {
  const i = SERVICE.indexOf("Cal.gridHtml(diasDelCalendario(");
  assert.ok(i > 0);
  const call = SERVICE.slice(i, SERVICE.indexOf("})", i));
  assert.match(call, /disableMissing: true/);
  assert.match(call, /trimTrailing: true/);
});

test("J10 guard: a calendar that does not ask keeps whole months", () => {
  const html = gridHtml(DIAS, { dateAttr: "data-slot-date", today: "2026-12-04" });
  assert.match(html, /data-slot-date="2027-01-31"/);
});
