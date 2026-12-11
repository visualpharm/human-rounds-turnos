// Agent usability study 2026-11-30, round 22. Each fix is pinned by what the
// patient reads; the wizard cannot run alone, so its pins read the source
// (the house style of usability-round20). Search fixes (J2) are in
// search-lay-words.test.mjs; the translation echo (J4) in test_translate.py;
// the hold's doctor (J6, server) in test_usability_round22.py.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { runtime } from "./lineage/runtime.mjs";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const SRC = ["service.mjs", "service-logic.mjs"].map((f) => fs.readFileSync(path.join(ROOT, "app/modules/turnos", f), "utf8")).join("\n");

// J5 (c6, Portuguese): «Encaminhamento» ran into its value in a fixed 118px
// label column. The column is one for every row and as wide as the longest
// label of the language on screen, capped so a long one wraps.
test("the receipt's label column fits the longest label of the language", () => {
  assert.doesNotMatch(SRC, /\.wz-success-row\{display:grid;grid-template-columns:\d+px/);
  // (the rows under the receipt's appointment card)
  assert.match(SRC, /\.wz-success-rows\{[^}]*grid-template-columns:fit-content\(40%\) minmax\(0,1fr\)/);
  assert.match(SRC, /"\.wz-success-row\{display:contents;\}"/);
  // the phone keeps label over value
  assert.match(SRC, /\.wz-success-rows\{grid-template-columns:minmax\(0,1fr\);\}/);
  assert.match(SRC, /\.wz-success-lab\{[^}]*overflow-wrap:break-word/);
  // every shipped language's longest label: these must fit, not be cut
  const longest = {};
  for (const lang of fs.readdirSync(path.join(ROOT, "locales"))) {
    const d = JSON.parse(fs.readFileSync(path.join(ROOT, "locales", lang, "service.json"), "utf8"));
    longest[lang] = ["service.success.row_order", "service.who_sees", "service.success.row_datetime"]
      .map((k) => d[k] || "").sort((a, b) => b.length - a.length)[0];
  }
  assert.equal(longest.pt, "Encaminhamento");
});

// J6 (c4): Confirmá of a turno that confirms itself named nobody; the receipt
// then named the doctor the server put on it. The hold answers with that
// doctor, and Confirmá and the receipt both read ONE function.
test("Confirmá names the professional the receipt names, through one function", () => {
  assert.match(SRC, /function profesionalDelTurno\(respuesta\)/);
  // the hold's answer is kept for the time it was taken for
  assert.match(SRC, /wiz\.holdMedico = med && med\.nombre \? \{ dia: dia, hora: hora, nombre: String\(med\.nombre\), id: med\.id \? String\(med\.id\) : null \} : null;/);
  // the receipt and the confirm card both ask it
  assert.match(SRC, /var atiende = profesionalDelTurno\(respuesta\);/);
  assert.match(SRC, /: conHoraDe\.length > 1 \? \(suyo \? suyo\.nombre : ""\) : profesionalDelTurno\(\);/);
  // the receipt never pairs a hold's name with a request the desk still reviews
  // (the code review then held an approved turno to the server's doctor alone:
  // behaviour below, «an approved turno names only…»)
  assert.match(SRC, /var porHold = h && !r\.estado && /);
  // forgetting or releasing the time forgets the name
  assert.ok((SRC.match(/wiz\.holdMedico = null;/g) || []).length >= 2);
  // exactly one copy of the «who sees the patient» chain
  assert.equal((SRC.match(/wiz\.slotMedico \|\| r\.medico_asignado/g) || []).length, 1);
  assert.equal((SRC.match(/wiz\.slotMedico \|\| respuesta\.medico_asignado/g) || []).length, 0);
});

// Code review of round 22. The functions run for real in a VM
// (tests/lineage/runtime.mjs); only their boundaries are doubles.
const FILE = "app/modules/turnos/service.mjs";

// J33 stays: an approved turno names the doctor the server put on it, or
// nobody — never the hold's name, which «Mis turnos» would not show.
test("an approved turno names only the doctor the server assigned", () => {
  const wiz = { slotDia: "2026-12-01", slotHora: "14:40", slotMedico: null,
                holdMedico: { dia: "2026-12-01", hora: "14:40", nombre: "Ana García" } };
  const c = runtime(FILE, ["profesionalDelTurno"], { wiz });
  assert.equal(c.profesionalDelTurno({ estado: "aprobada" }), "");
  assert.equal(c.profesionalDelTurno({ estado: "aprobada", medico_asignado: "Luis Paz" }), "Luis Paz");
  // a request the desk still reviews: nobody from the hold either
  assert.equal(c.profesionalDelTurno({ estado: "pendiente" }), "");
  // Confirmá, before sending: the hold names who the turno will carry
  assert.equal(c.profesionalDelTurno(), "Ana García");
  // the hold of another time names nobody
  wiz.slotHora = "15:00";
  assert.equal(c.profesionalDelTurno(), "");
});

function holdRuntime(globals) {
  const posts = [];
  const answer = globals.answer;
  const c = runtime(FILE, ["holdTomar", "medicoDelTurnoPedido"], Object.assign({
    servicio: { id: "clinica" }, UNICO: null, cambio: null,
    saveHoldToken() {}, avisoDelServidor: () => "", Date,
    fetch: async (_url, opts) => {
      posts.push(JSON.parse(opts.body));
      return { status: 200, json: async () => answer };
    },
  }, globals), "var holdGen = 0, holdMotivo = 'taken', holdAviso = '';");
  return { c, posts };
}

// The hold and the booking resolve the same doctor: the hold asks with the
// preference the booking will send (`slot_medico_id`).
test("the hold asks for the doctor the booking will ask for", async () => {
  const wiz = { holdToken: null, slotMedicoId: null };
  const ok = { token: "t", ttl_min: 15 };
  let h = holdRuntime({ wiz, answer: ok });
  await h.c.holdTomar("2026-12-01", "14:40", "m9");
  assert.equal(h.posts[0].medico_id, "m9");
  // the service's one person
  h = holdRuntime({ wiz, UNICO: { id: "m3", nombre: "Uno" }, answer: ok });
  await h.c.holdTomar("2026-12-01", "14:40", "");
  assert.equal(h.posts[0].medico_id, "m3");
  // «Cambiar día» of an approved turno: its own doctor, as `_moved_to_doctor` keeps it
  h = holdRuntime({ wiz, cambio: { estado: "aprobada", medico_asignado_id: "m5" }, answer: ok });
  await h.c.holdTomar("2026-12-01", "14:40", "");
  assert.equal(h.posts[0].medico_id, "m5");
  // the unnamed grid of a shared agenda: no preference
  h = holdRuntime({ wiz, answer: ok });
  await h.c.holdTomar("2026-12-01", "14:40", "");
  assert.equal(h.posts[0].medico_id, undefined);
  // every take passes the doctor of the time it was picked with
  assert.match(SRC, /holdTomar\(pre\.dia, pre\.hora, pre\.medico_id\)/);
  assert.match(SRC, /holdTomar\(dia, hora, medicoId\)/);
  assert.match(SRC, /holdTomar\(dia, hora, wiz\.slotMedicoId\)/);
});

// A keep-alive renewal asks for no doctor and keeps the one already known.
test("a renewal keeps the doctor the take named", async () => {
  const wiz = { holdToken: "t", slotMedicoId: null,
                holdMedico: { dia: "2026-12-01", hora: "14:40", nombre: "Ana García" } };
  const h = holdRuntime({ wiz, answer: { token: "t", ttl_min: 15 } });
  await h.c.holdTomar("2026-12-01", "14:40", "", true);
  assert.equal(h.posts[0].renovar, true);
  assert.equal(wiz.holdMedico.nombre, "Ana García");
  assert.match(SRC, /function holdRenovar\(\) \{\n\s+if \(wiz\.slotDia && wiz\.slotHora\) holdTomar\(wiz\.slotDia, wiz\.slotHora, wiz\.slotMedicoId, true\);/);
});
