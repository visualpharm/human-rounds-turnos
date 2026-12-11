// Agent usability study 2026-11-28, round 5. Each fix the judge ordered is
// pinned here by what the patient reads.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const json = (p) => JSON.parse(read(p));
const SERV = json("packs/example-town/servicios.json").servicios;
const service = read("app/modules/turnos/service.mjs") + "\n" + read("app/modules/turnos/service-logic.mjs");

const campo = (s) => ({ principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []),
                        excluidas: s.palabras_excluidas || [] });

test("J67: a mother asking about her newborn's hearing finds the newborn hearing test", () => {
  // A bare "audición" also fits an adult's hearing test: both must be offered.
  const bare = S.buscar(SERV, "audición", campo, "es").map((r) => r.nombre);
  assert.ok(bare.some((n) => /Otoemisiones/.test(n)), bare.join(" ; "));
  // Once the baby is named, the newborn test leads.
  for (const q of ["audicion bebe", "recién nacido", "oído del bebé", "audición del bebé"]) {
    const out = S.buscar(SERV, q, campo, "es").map((r) => r.nombre);
    assert.match(out[0] || "", /Otoemisiones/, q + " -> " + out.join(" ; "));
  }
});

test("J68: a child added from «¿Sacás turnos para tus hijos?» is who the turno is for", () => {
  const ofrecer = service.slice(service.indexOf("function pacienteElegido("), service.indexOf("PASO 4 · Confirmá"));
  assert.ok(ofrecer.length > 100);
  assert.match(ofrecer, /function pacienteElegido\(dep\) \{\s*wiz\.paciente = dep \|\| wiz\.usuario;/);
  assert.match(ofrecer, /onDone = onDone \|\| pacienteElegido;/);
  assert.match(ofrecer, /stepAgregarPaciente\(function \(dep\)[\s\S]{0,200}aptosPorEdad\(\[dep\], servicio\)[\s\S]{0,120}onDone\(dep\)/);
});

const cards = read("static/platform/appointment-card.mjs");
const widget = read("static/platform/chat-widget.mjs");
const es = Object.assign({}, json("locales/es/service.json"), json("locales/es/account.mine.json"));
const en = Object.assign({}, json("locales/en/service.json"), json("locales/en/account.mine.json"));

test("J66: the pending card names the doctor the patient chose", () => {
  assert.match(cards, /var medNombre = it\.medico_asignado \|\| it\.medico_pedido;/);
});

test("J71: an open card links to the patient's own order", () => {
  assert.match(cards, /it\.tiene_orden && it\.id != null && it\.turno_pasado !== true/);
  assert.match(cards, /"\/api\/requests\/' \+ encodeURIComponent\(it\.id\) \+\s*'\/order" target="_blank"/);
});

test("J70: the service's fasting gives way to the order's, on the receipt and the card", () => {
  assert.match(service, /function prepCardHtml\(entry, ordenGana\)/);
  assert.match(service, /var ordenGana = !!\(wiz\.token \|\| wiz\.ordenRaw \|\| \(wiz\.ai && wiz\.ai\.preparacion_de_servicio\)\);/);
  // round 8: said once, under the first study that fasts
  assert.match(cards, /if \(it\.prep_de_servicio && !ordenDicha && \(ordenDicha = true\)\) pasos\.push\(T\("account\.mine\.requests\.order_fasting_wins"/);
  for (const k of ["service.prep.order_fasting_wins", "account.mine.requests.order_fasting_wins"]) {
    assert.ok(es[k] && en[k], k);
  }
});

test("J72: on a phone, a chat link into a service folds the chat away", () => {
  // Since round 26 (J8) every link of the site does, not only /service/:
  // tests/usability-round26-chat-links.test.mjs and chat-widget-native.test.mjs.
  const h = widget.slice(widget.indexOf("5 J72"), widget.indexOf("[data-chat-action]"));
  assert.ok(h.length > 100);
  assert.match(widget, /if \(!href \|\| target === "_blank"\) return null;/);
  assert.match(h, /\(max-width:700px\)/);
  assert.match(h, /if \(plan\.cerrar && opened\) cerrar\(\);/);
});

test("J73: the booking limit is said over the time grid, dark, with only its links in the accent", () => {
  const f = service.slice(service.indexOf("var limiteLectura = null;"), service.indexOf("function perdido("));
  assert.ok(f.length > 200);
  // never while moving a turno or on the phone that only uploads the order; never blocking
  assert.match(f, /if \(!limite \|\| CAMBIO \|\| PAIR\)/);
  assert.match(service, /it\.estado === "pendiente" \|\| \(it\.estado === "aprobada" && it\.turno_pasado !== true\)/);
  assert.match(f, /\/account#turnos/);
  assert.match(service, /book\?slots=1&change=/);
  assert.match(service, /setSub\(slotIntro\(\)\);\n\s*mostrarLimite\(host\);/);
  assert.match(service, /\.wz-limite-aviso\{[^}]*color:var\(--text\)/);
  // the refusal on Confirmar reads dark too
  assert.match(service, /show\(res\.j\.detalle, "err"\);\n[^\n]*\n\s*msg\.style\.color = "var\(--text\)";/);
  for (const k of ["service.slots.limit_one", "service.slots.limit_many", "service.slots.limit_change_day", "service.slots.limit_my_turnos"]) {
    assert.ok(es[k] && en[k], k);
  }
  assert.match(es["service.slots.limit_many"], /\{n\}/);
});
