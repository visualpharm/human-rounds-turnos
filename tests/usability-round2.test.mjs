// Agent usability study 2026-11-28, round 2 (six more patient scenarios). Each
// fix the judge ordered is pinned here by what the patient reads; the long
// search (J19) lives in test_searches and the centers map (J28) in
// test_centros_tiles.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card as apptCard, receiptHtml } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const json = (p) => JSON.parse(read(p));
const service = read("app/modules/turnos/service.mjs");

function fn(src, name) {
  const start = src.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " exists");
  const indent = src.slice(src.lastIndexOf("\n", start) + 1, start);
  const end = src.indexOf("\n" + indent + "}", start);
  return src.slice(start, end);
}

test("J18: a symptom in the person's words reaches psychology, and nothing found still leads somewhere", () => {
  const search = read("static/platform/search.mjs");
  for (const word of ["duermo", "insomnio", "triste", "angustia", "ansiedad", "nervios", "estres"]) {
    assert.match(search, new RegExp("\\b" + word + ': "psicolog"'), word);
  }
  const home = read("templates/index.html");
  // Only for a phrase that found nothing at all; the service by its id, never
  // by its translated name; the examples and the directory stay under it.
  assert.match(home, /if \(!svs\.length && !mds\.length && !otras\.length && !lnks\.length && q\.indexOf\(" "\) > 0\) \{\s*orienta = SERV\.filter\(/);
  assert.match(home, /\/\^\(medicina-general\|clinica-medica\)\(-\|\$\)\/\.test\(String\(s\.id \|\| ""\)\)/);
  assert.match(home, /dir\.style\.display = guiado \? "" : "none";\s*if \(guiado\) \$\("#ejemplos"\)\.style\.display = "";/);
  assert.match(home, /T\("home\.results\.empty_guide", \{ q: q \},/);
  for (const lang of ["es", "en"]) {
    assert.ok(json("locales/" + lang + "/home.json")["home.results.empty_guide"].includes("{q}"), lang);
  }
});

test("J20: a preparation guide states its fasting hours once", () => {
  const guides = read("packs/example-town/estudios-preparacion.json");
  const entries = [];
  JSON.parse(guides, (key, value) => {
    if (value && typeof value === "object" && typeof value.nota === "string") entries.push(value);
    return value;
  });
  assert.ok(entries.length > 0);
  for (const entry of entries) {
    // The hours live in the guide's own fasting field; the note never opens by
    // restating them (the patient read 8 hours above and 6 to 8 below).
    assert.doesNotMatch(entry.nota, /^(Ayuno (estándar )?de \d|El ayuno para sólidos suele)/, entry.nota);
  }
});

test("J23: every variant of the receipt's contact line links to «Mis turnos»", () => {
  const contact = fn(service, "successContactHtml");
  const returns = contact.match(/return [^;]+;/g) || [];
  assert.ok(returns.length >= 2);
  for (const r of returns) assert.match(r, /misTurnos|seguir\(|tambien/, r);
});

test("J24: a slot with no named professional says who assigns one, wherever the turno is shown", () => {
  const card = fn(service, "turnoCardHtml");
  assert.match(card, /var conHora = !!\(wiz\.slotDia && wiz\.slotHora\);/);
  assert.match(card, /\(conHora && !wiz\.slotMedico && !confirmaAlEnviar && !centroAnimales\(\)\)/);
  assert.match(card, /T\("service\.assigned_by_center", null, "El profesional lo asigna el centro\."\)/);
  // The receipt: the request just sent, a time and nobody named, says it on
  // the card; the doctor of the time is named instead.
  const line = '<div class="pt-medico">El profesional lo asigna el centro.</div>';
  const sent = { slotDia: "2031-03-04", slotHora: "09:00", successResp: { id: 7, estado: "pendiente" } };
  assert.ok(receiptHtml(sent).includes(line));
  const named = receiptHtml({ ...sent, slotMedico: "Dra. Uno", slotMedicoId: "uno" });
  assert.ok(!named.includes(line), "a named doctor");
  assert.match(named, /<div class="pt-medico"><a href="\/doctor\/uno">Dra\. Uno<\/a><\/div>/);
  // Round 3 (J33): an approved turno names the doctor the server assigned.
  const asignado = receiptHtml({ ...sent, successResp: { id: 7, estado: "aprobada", medico_asignado: "Dr. Dos" } });
  assert.match(asignado, /<div class="pt-medico">Dr\. Dos<\/div>/);
  // Moving a turno to another doctor's slot names both.
  assert.match(fn(service, "stepCambio"), /T\("service\.change\.other_doctor",/);
  // Mis turnos: the real card (static/platform/appointment-card.mjs) says it
  // for a turno with a time and nobody named, pending or approved.
  const draw = (it) => apptCard({ dates: null }).cardHtml({ id: 1, servicio_id: "svc", ...it }, { idx: 0 });
  const approved = { estado: "aprobada", turno_dt: "2031-03-04T09:00:00-03:00", turno_pasado: false };
  const pending = { estado: "pendiente", turno_pedido: "2031-03-04T09:00:00-03:00" };
  assert.ok(draw(approved).includes(line));
  assert.ok(draw(pending).includes(line));
  assert.ok(!draw({ ...approved, medico_asignado: "Dra. Uno" }).includes(line), "a named doctor");
  assert.ok(!draw({ ...approved, animal_nombre: "Firulais" }).includes(line), "an animal's turno");
  assert.ok(!draw({ ...approved, turno_pasado: true }).includes(line), "a past turno");
  assert.ok(!draw({ ...approved, hsi_imported: true }).includes(line), "a turno that came from the EMR");
  assert.ok(!draw({ estado: "pendiente" }).includes(line), "a request with no time");
  assert.match(read("static/platform/appointment-card.mjs"),
    /T\("account\.mine\.requests\.assigned_by_center", null, "El profesional lo asigna el centro\."\)/);
  for (const lang of ["es", "en"]) {
    const s = json("locales/" + lang + "/service.json");
    assert.ok(s["service.assigned_by_center"] && s["service.who_sees"], lang);
    assert.ok(s["service.change.other_doctor"].includes("{medico}") && s["service.change.other_doctor"].includes("{antes}"), lang);
    assert.ok(json("locales/" + lang + "/account.mine.json")["account.mine.requests.assigned_by_center"], lang);
  }
});

test("the demo's Zoonosis page gives the same address and phone as its center", () => {
  const center = json("packs/example-town/centros-salud.json").centros.find((c) => c.slug === "sampleton-zoonosis");
  const page = read("packs/example-town/enlaces.json");
  assert.ok(center && center.address && center.phone);
  assert.ok(page.includes('"direccion": "' + center.address + '"'), center.address);
  assert.ok(page.includes('"telefono": "' + center.phone + '"'), center.phone);
});

test("J30: the doctor form fills a missing name part from the rest of the full name", () => {
  const src = read("static/platform/admin-content.mjs");
  const split = new Function(fn(src, "splitNombreLegacy") + "\n}\nreturn splitNombreLegacy;")();
  assert.deepEqual(split("María Ana Soto Ledesma", "", "Soto Ledesma"), { pila: "María Ana", apellido: "Soto Ledesma" });
  assert.deepEqual(split("Mario Diaz Ferrer", "", "Díaz Ferrer"), { pila: "Mario", apellido: "Díaz Ferrer" });
  assert.deepEqual(split("Mario Díaz Ferrer", "Mario", ""), { pila: "Mario", apellido: "Díaz Ferrer" });
  assert.deepEqual(split("Ana Ruiz", "", "Gómez"), { pila: "", apellido: "Gómez" });
  assert.deepEqual(split("Juan Pérez"), { pila: "Juan", apellido: "Pérez" });
  assert.deepEqual(split("Alicia Méndez", "Alicia", "Méndez"), { pila: "Alicia", apellido: "Méndez" });
  assert.match(src, /splitNombreLegacy\(it\.nombre, it\.nombre_pila, it\.apellido\)/);
});

test("J21: an order the reading could not place follows the person to the service they pick", () => {
  const at = service.indexOf("ordenPrecargada = sub;");
  assert.ok(at > 0);
  const block = service.slice(at - 700, at + 80);
  // Fresh, stamped by the upload page, and only when nothing was recognised.
  assert.match(block, /sessionStorage\.getItem\("st_order_pending"\)/);
  assert.match(block, /sub && sub\.token && sub\.ts && nada && Date\.now\(\) - sub\.ts < 30 \* 60 \* 1000/);
  assert.match(block, /ponerOrdenEnUrl\(sub\.token\);/);
  assert.match(read("app/modules/turnos/upload-order.mjs"), /ts: ?Date\.now\(\)/);
});
