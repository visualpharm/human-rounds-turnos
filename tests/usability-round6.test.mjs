// Agent usability study 2026-11-28, round 6. Each fix is pinned here by what
// the patient reads.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const service = read("app/modules/turnos/service.mjs");

// The wizard's matcher, taken from its pure-logic module (the wrappers stay in service.mjs).
const logic = read("app/modules/turnos/service-logic.mjs");
const src = logic.slice(logic.indexOf("function keywordIn(k, t)"), logic.indexOf("export function matchPrep(")).replace(/^export /, "");
const keywordIn = new Function(src + "\nreturn keywordIn;")();

test("a guide keyword counts only at the start of a word (kinesiology is no CT scan)", () => {
  assert.ok(src.length > 50);
  assert.equal(keywordIn("tac", "kinesiologia y rehabilitacion"), false);
  assert.equal(keywordIn("tac", "tac de cerebro"), true);
  assert.equal(keywordIn("tac", "rehabilitacion y tac"), true);
  assert.equal(keywordIn("ecografia", "ecografias obstetricas"), true);
  assert.equal(keywordIn("", "tac"), false);
  assert.match(logic, /if \(keywordIn\(k, t\) && k\.length > bestLen\)/);
});

test("the newborn hearing test asks for the order only through the guide's order field", () => {
  for (const p of ["packs/example-town/estudios-preparacion.json", "packs/global/estudios-preparacion.json"]) {
    const e = JSON.parse(read(p)).estudios.find((x) => x.id === "otoemisiones-acusticas");
    assert.ok(e, p);
    assert.ok(!e.traer.some((l) => /orden/i.test(l)), p + ": " + e.traer.join(" ; "));
    assert.ok(e.orden && e.orden.opcional && e.orden.requerida, p);
  }
});

// J83, widened by round 8 J104: every guide is the catalog's, so with an order
// sent the receipt adds that the order's own fasting wins.
test("the receipt says the order's fasting wins whenever an order was sent", () => {
  assert.match(service, /var ordenGana = !!\(wiz\.token \|\| wiz\.ordenRaw \|\| \(wiz\.ai && wiz\.ai\.preparacion_de_servicio\)\);/);
  // After a reload the restored receipt keeps the flag.
  assert.match(service, /preparacion_de_servicio: !!request\.prep_de_servicio/);
  // The «Subí tu orden» result says it too.
  const upload = read("app/modules/turnos/upload-order.mjs");
  // Since round 9 (J122) once, under the hours of the first card with fasting.
  assert.match(upload, /if \(!ganaDicha && Prep && Prep\.ayuno\(e\)\.hay\) \{/);
  assert.match(upload, /T\("upload\.result\.order_fasting_wins"/);
});

// J82: the notice read `dni` off /api/account/me's top level, but the answer
// is {usuario: {...}} — it never showed. Run the wizard's own code on that answer.
test("the booking-limit notice finds the signed-in patient in /api/account/me's real answer", async () => {
  const f = service.slice(service.indexOf("var limiteLectura = null;"), service.indexOf("function mostrarLimite("));
  assert.ok(f.length > 200);
  const reader = service.slice(service.indexOf("function usuarioDe(j)"), service.indexOf("\n", service.indexOf("function usuarioDe(j)")));
  assert.ok(reader.length > 40, "the wizard has one reader of the session's answer");
  const make = new Function("data", "servicio", "CAMBIO", "PAIR", "sesionPrefetch", "fetchSesion", "fetch", "onlyDigits", "T", "esc", "servicioNombre",
    reader + "\n" + f + "\nreturn turnosAbiertos;");
  const me = { usuario: { dni: "41331665", nombre: "Graciela" } };
  const lista = [{ id: 7, servicio_id: "odontologia-lakeview-clinic", paciente_dni: "41331665", estado: "pendiente" }];
  const fetchStub = async (url) => ({ ok: true, json: async () => (String(url) === "/api/requests" ? lista : me) });
  const turnosAbiertos = make({ limite_turnos: 1 }, { id: "odontologia-lakeview-clinic" }, "", "", null,
    async () => me, fetchStub, (s) => String(s).replace(/\D/g, ""), (_k, _v, s) => s, (s) => s, () => "Odontología");
  const info = await turnosAbiertos();
  assert.ok(info, "the patient at the limit gets the notice");
  assert.equal(info.limite, 1);
  assert.equal(info.abiertas.length, 1);
});

// J84: the card says the hours, then the note; a note never hides them.
test("the card's prep box shows the fasting hours before a note without numbers", async () => {
  // The box of the real card (static/platform/appointment-card.mjs).
  const Prep = { ayuno: (e) => e.ay, antes: () => [], traer: () => [] };
  const prepBoxHtml = (it) => prepBox(Prep, it);
  const html = prepBoxHtml({ preparacion: [{ ay: { hay: true, texto: "Ayuno de 8 horas.", nota: "Vení con la vejiga llena." } }] });
  assert.ok(html.indexOf("Ayuno de 8 horas.") > 0 && html.indexOf("Ayuno de 8 horas.") < html.indexOf("Vení con la vejiga llena."), html);
  const own = prepBoxHtml({ preparacion: [{ ay: { hay: true, texto: "Ayuno de 8 horas.", nota: "Ayuno de 6 a 8 horas." } }] });
  assert.ok(!own.includes("Ayuno de 8 horas."), own);
  assert.ok(own.includes("Ayuno de 6 a 8 horas."), own);
  // A note that only mentions a number (the lab's 12 h caveat) never hides the 8 h rule.
  const lab = prepBoxHtml({ preparacion: [{ ay: { hay: true, texto: "Ayuno de 8 horas. Podés tomar agua.",
    nota: "Para perfil lipídico algunos laboratorios piden hasta 12 horas." } }] });
  assert.ok(lab.includes("Ayuno de 8 horas. Podés tomar agua."), lab);
  assert.ok(lab.includes("hasta 12 horas"), lab);
});

// J81: «Cambiar día» kept the grid on every doctor, so the move could land with
// someone else. The wizard's own startCambio now keeps the patient's doctor.
test("moving the day keeps the doctor the patient picked", async () => {
  const body = service.slice(service.indexOf("function startCambio() {"), service.indexOf("function cambioAntes() {"));
  assert.ok(body.length > 200);
  const run = async (s, preferido) => {
    const state = { pref: preferido, rendered: 0 };
    const make = new Function("fetch", "CAMBIO", "servicio", "TURNOS", "renderSlots", "stepHorario", "window", "state",
      "var cambio = null; var MIS_TURNOS = '/my-requests'; var PREFERRED_MEDICO = state.pref; var slotParam = function () { return null; };\n" +
      // a turno not in the EMR: not held to its doctor (the held cases: tests/service-change-day.test.mjs)
      "var cambioFijo = function () { return false; }; var fijarEnSuMedico = function () { return false; };\n" + body +
      "\nreturn function () { startCambio(); return new Promise(function (r) { setTimeout(function () { state.pref = PREFERRED_MEDICO; r(state); }, 0); }); };");
    const go = make(async () => ({ ok: true, json: async () => ({ solicitud: s }) }), "9", { id: "ecografia" }, [{}],
      () => { state.rendered++; }, () => {}, { location: { replace() {} } }, state);
    return go();
  };
  const pend = await run({ estado: "pendiente", servicio_id: "ecografia", medico_pedido_id: "dra-gomez" }, "");
  assert.equal(pend.pref, "dra-gomez");
  assert.equal(pend.rendered, 1);
  const apr = await run({ estado: "aprobada", servicio_id: "ecografia", medico_asignado_id: "dr-paz", medico_pedido_id: "dra-gomez" }, "");
  assert.equal(apr.pref, "dr-paz");
  const url = await run({ estado: "pendiente", servicio_id: "ecografia", medico_pedido_id: "dra-gomez" }, "dr-luna");
  assert.equal(url.pref, "dr-luna");
});
