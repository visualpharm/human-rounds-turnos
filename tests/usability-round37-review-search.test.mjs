/* usability-round37-review-search.test.mjs — code review of usability round 37,
   the home search order and the walk-in sign.

   F5: porCentroNombrado's cluster-family step lifted every row of the family
   at the named center above the rest, stronger matches included:
   «ecografía obstétrica en el CAPS Norte» listed the CAPS's abdominal
   ultrasound above the obstetric one elsewhere. A row at the named center
   now passes only rows that match the sentence's words no better than it
   does (Search.porCentroNombrado). There is no server-side ranking of the
   home search: the page (templates/index.html) and its first-paint twin
   (tests/fixtures/round29-home.mjs `inicio`) run the same function.

   F9: abiertaAntes promoted a 24-hour walk-in from its raw hours, while the
   row itself reads «Hoy cerrado» when its own source is shut today. The page
   now passes the row's own reading (Listing.abiertaSiempre, over
   Listing.walkinLectura): a row that does not read open round the clock now
   never moves up. English time words: tiempoDe has no English path (sinTiempo
   answers null for "en"), so none is added.

   F10 (not real, pinned): a holiday today whose window has ended is not
   named before tomorrow's window (hours.mjs, twin of hours_parse).

   Run:  node --test tests/usability-round37-review-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as L from "../static/platform/listing.mjs";
import * as H from "../static/platform/hours.mjs";

const CENTROS = [{ slug: "hospital-pinamar", name: "Hospital de Pinamar" }, { slug: "caps-norte", name: "CAPS Norte" }];
const OBST = { id: "eco-obst-hospital", nombre: "Ecografía obstétrica", centro: "hospital-pinamar", cluster: "ecografia" };
const ABD = { id: "eco-abd-caps", nombre: "Ecografía abdominal", centro: "caps-norte", cluster: "ecografia" };
const GEN = { id: "eco-gen-hospital", nombre: "Ecografía general", centro: "hospital-pinamar", cluster: "ecografia" };
const ids = (rows) => rows.map((r) => r.id);

test("F5: a weaker match at the named center does not pass a stronger one", () => {
  const rows = [OBST, ABD];
  assert.deepEqual(ids(S.porCentroNombrado(rows, "ecografia obstetrica en el caps norte", CENTROS, "es")), [OBST.id, ABD.id]);
});

test("F5: equal matches still put the named center first", () => {
  assert.deepEqual(ids(S.porCentroNombrado([GEN, ABD], "ecografia en el caps norte", CENTROS, "es")), [ABD.id, GEN.id]);
});

test("F5: a stronger match at the named center still goes first", () => {
  const obstCaps = Object.assign({}, OBST, { id: "eco-obst-caps", nombre: "Ecografía obstétrica de control", centro: "caps-norte" });
  assert.deepEqual(ids(S.porCentroNombrado([GEN, obstCaps], "ecografia obstetrica en el caps norte", CENTROS, "es")),
    [obstCaps.id, GEN.id]);
});

const campoServicio = (s) => ({ principal: [s.nombre], resto: [s.horario], enteras: [], excluidas: [] });
const hoy = H.diaInstalacion();
const DENTAL = { id: "odontologia-urgencias", nombre: "Odontología - Urgencias", centro: "caps-norte", modo: "walkin",
  horario: "Lunes de 11:30 a 12 h; Martes de 11:30 a 12 h", proximo: { kind: "walkin", horario: "Lunes de 11:30 a 12 h; Martes de 11:30 a 12 h" } };
const H24 = "Las 24 horas, todos los días";
const GUARDIA = { id: "guardia", nombre: "Guardia", centro: "hospital-pinamar", modo: "walkin", horario: H24,
  proximo: { kind: "walkin", horario: H24 } };
const GUARDIA_CERRADA = Object.assign({}, GUARDIA, { proximo: { kind: "walkin", horario: H24, cerrado: [hoy] } });

test("F9: the row's own reading decides: shut today, it never moves up", () => {
  assert.equal(typeof L.abiertaSiempre, "function");
  const rows = [DENTAL, GUARDIA_CERRADA];
  assert.deepEqual(ids(S.abiertaAntes(rows, S.norm("urgencia dental de noche"), campoServicio, "es", L.abiertaSiempre)),
    [DENTAL.id, GUARDIA.id]);
});

test("F9: open round the clock by its reading, it still goes up", () => {
  assert.deepEqual(ids(S.abiertaAntes([DENTAL, GUARDIA], S.norm("urgencia dental de noche"), campoServicio, "es", L.abiertaSiempre)),
    [GUARDIA.id, DENTAL.id]);
});

test("F9: the home page and its twin pass the row's reading", () => {
  const html = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  assert.match(html, /Search\.abiertaAntes\(svs, q, campoServicio, null, Listing\.abiertaSiempre\)/);
  const twin = readFileSync(new URL("./fixtures/round29-home.mjs", import.meta.url), "utf8");
  assert.match(twin, /S\.abiertaAntes\(svs, q, campoServicio, null, L\.abiertaSiempre\)/);
});

test("F10 (pinned): a holiday whose window has ended is not named before tomorrow", () => {
  const sign = "Lunes de 8 a 12 h; Martes de 8 a 12 h";
  // Instants with an explicit installation offset (Buenos Aires, UTC-3, no
  // DST): `estado` reads the installation's wall clock, so a process-local
  // `new Date(y, m, d, h)` moved with the runner's TZ (UTC in CI).
  assert.equal(H.estado(sign, new Date("2026-12-07T07:00:00-03:00"), ["2026-12-07"]).salta, 0);
  const tarde = H.estado(sign, new Date("2026-12-07T13:00:00-03:00"), ["2026-12-07"]);
  assert.equal(tarde.salta, undefined);
  assert.equal(tarde.off, 1);
});
