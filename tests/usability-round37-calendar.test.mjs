/* usability-round37-calendar.test.mjs — usability round 37, J7 (c2, c4): a
   tap on a day nobody works (Clínica on a Monday) did nothing; the server now
   lists that day among the block's greyed days (`no_atiende`, held by
   tests/test_usability_round37_calendar.py). This pins the wizard side: the
   wizard's own `diasDelCalendario` (cut from service.mjs and run as is) turns
   such a day into a live greyed cell carrying its sentence, never a disabled
   one, so the tap handler reaches the `.wz-calendar-dia` box and replaces the
   sentence shown before. One render for booking and «Cambiar día u hora».

   Run:  node --test tests/usability-round37-calendar.test.mjs   (from the root) */
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import { gridHtml } from "../static/platform/calendar-grid.mjs";

import { diasDelCalendario } from "../app/modules/turnos/service-logic.mjs";

const SERVICE = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
const ctx = { dias: (libres, grises) => diasDelCalendario(libres, grises, (k, v, f) => f) };

test("J7: a day nobody works is a live greyed cell that says why", () => {
  const texto = "Clínica no atiende los lunes.";
  const dias = ctx.dias(["2026-12-15"], [{ dia: "2026-12-14", estado: "no_atiende", texto }]);
  const html = gridHtml(JSON.parse(JSON.stringify(dias)), { dateAttr: "data-slot-date", disableMissing: true,
    today: "2026-12-14", fromToday: true, trimLeading: true, trimTrailing: true });
  const celda = html.match(/<button[^>]*data-slot-date="2026-12-14"[^>]*>/);
  assert.ok(celda, html);
  assert.doesNotMatch(celda[0], /disabled/);
  assert.match(celda[0], /medcal-cerrado/);
  assert.ok(html.includes(texto));
});

test("J7: the tap of a listed grey day opens the box before any disabled check could stop it", () => {
  // the handler returns on `day.disabled` only; a listed day is never disabled
  assert.match(SERVICE, /if \(day\.disabled\) return;[\s\S]{0,400}var gris = dkey && \(wiz\.diasGrises\[dkey\] \|\| \{\}\)\[day\.getAttribute\("data-slot-date"\)\];\s*if \(gris\) \{\s*wiz\.diaGrisAbierto\[dkey\] = gris\.dia;\s*mostrarDiaGris\(day, gris, true\);/);
});
