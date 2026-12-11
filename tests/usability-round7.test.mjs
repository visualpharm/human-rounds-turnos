// Agent usability study 2026-11-28, round 7. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));
const esc = (s) => String(s);

// J98: the chat's AI notice fallback is the Spanish catalog's text, word for word.
test("the chat's AI notice fallback equals the Spanish catalog", () => {
  const es = JSON.parse(read("locales/es/ai.json"))["ai.notice.chat"];
  const widget = read("static/platform/chat-widget.mjs");
  assert.ok(widget.includes('T("ai.notice.chat", null, ' + JSON.stringify(es) + ")"));
});

// J99: a reply that introduces the times with a colon keeps what follows
// the times below them, not above.
test("the chat splits the reply at the line that ends in a colon", () => {
  const widget = read("static/platform/chat-widget.mjs");
  const partir = new Function(between(widget, "function partirEnDosPuntos(", "function addTurnosEnRespuesta(") + "\nreturn partirEnDosPuntos;")();
  assert.deepEqual(partir("Tengo estos turnos:\nSi ninguno te sirve, avisame."), ["Tengo estos turnos:", "Si ninguno te sirve, avisame."]);
  assert.equal(partir("Tengo estos turnos:"), null);
  assert.equal(partir("Sin dos puntos.\nOtra línea."), null);
  assert.equal(partir(""), null);
  // the LAST colon line introduces the times; an earlier one opens its own list
  assert.deepEqual(partir("Hay dos lugares:\n- Hospital\n- CAPS Norte\nLos turnos son:\n¿Cuál preferís?"),
    ["Hay dos lugares:\n- Hospital\n- CAPS Norte\nLos turnos son:", "¿Cuál preferís?"]);
  assert.deepEqual(partir("**Turnos disponibles:**\nAvisame cuál."), ["**Turnos disponibles:**", "Avisame cuál."]);
  assert.match(widget, /var partes = turnos\.length \? partirEnDosPuntos\(respuesta\) : null;/);
  assert.match(widget, /if \(partes\) addMsg\(partes\[1\], "asst", cuerpo\.enlaces\);/);
});

// J95: the limit notice names the turno she already holds.
test("the booking-limit notice says the day, the time and who attends", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function cuandoDe(it)", "function mostrarLimite(");
  const Dates = {
    paredInstalacion: (iso) => ({ dia: iso.slice(0, 10), hora: iso.slice(11, 16) }),
    amigableSemana: (dia, hora) => "Jueves " + Number(dia.slice(8, 10)) + ", " + hora,
  };
  const make = (D) => new Function("Dates", "servicioNombre", "T", "esc", "servicio", body + "\nreturn limiteAvisoHtml;")(
    D, () => "Pediatría", T, esc, { id: "pediatria" });
  const turno = { id: 9, turno_dt: "2026-12-03T08:00:00-03:00", medico_asignado: "Ana Pérez" };
  const html = make(Dates)({ limite: 1, abiertas: [turno] });
  assert.ok(html.startsWith("Ya tenés tu turno de Pediatría: Jueves 3, 08:00, con Ana Pérez. Se puede tener uno por vez."), html);
  assert.ok(html.includes("change=9"), html);
  // a request not yet confirmed says what she asked for, never «tu turno»
  const pedido = make(Dates)({ limite: 1, abiertas: [{ id: 4, turno_pedido: "2026-12-03T10:30" }] });
  assert.ok(pedido.startsWith("Ya pediste un turno de Pediatría: Jueves 3, 10:30. Se puede"), pedido);
  const conQuien = make(Dates)({ limite: 1, abiertas: [{ id: 5, hold: { dia: "2026-12-03", hora: "11:00" },
    medico_pedido: "Beto Gómez", medico_asignado: "Otro" }] });
  assert.ok(conQuien.startsWith("Ya pediste un turno de Pediatría: Jueves 3, 11:00, con Beto Gómez."), conQuien);
  // Without the dates module the notice still says the rule.
  const sin = make(null)({ limite: 1, abiertas: [turno] });
  assert.ok(sin.startsWith("Ya tenés tu turno de Pediatría: se puede tener uno por vez."), sin);
  // The notice waits for the dates module before it is written.
  assert.match(service, /Promise\.all\(\[turnosAbiertos\(\), datesLista\]\)/);
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(read("locales/" + lang + "/service.json"));
    for (const k of ["service.slots.limit_one_held", "service.slots.limit_one_held_doctor", "service.slots.pick_doctor",
      "service.slots.limit_one_asked", "service.slots.limit_one_asked_doctor"]) {
      assert.ok(cat[k], lang + " " + k);
    }
  }
});

// J91: a service grid with several doctors says the patient may choose one.
test("the service grid offers to pick who attends when several do", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function quienLink(medicoId, texto)", "// «Jueves 3, 08:00»");
  const window = { location: { search: "?slots=1&slot=2026-12-01T08:00" } };
  const quienes = new Function("window", "servicio", "esc", "T", body + "\nreturn quienesHtml;")(
    window, { id: "fonoaudiologia-maternity" }, esc, T);
  assert.equal(quienes([{ id: "a", nombre: "Ana" }]), "");
  assert.equal(quienes(null), "");
  const html = quienes([{ id: "a", nombre: "Ana Pérez" }, { id: "b", nombre: "Beto Gómez" }]);
  assert.ok(html.includes("Podés elegir quién te atiende:"), html);
  assert.ok(html.includes('href="/service/fonoaudiologia-maternity/book?slots=1&medico=a"'), html);
  assert.ok(html.includes("Beto Gómez"), html);
  assert.ok(!html.includes("slot=2026"), html);
  // round 8 J108: a preferred person's grid keeps the choice; a turno held to its doctor has
  // none and says so (round 24, J1: only one already in the EMR is held)
  assert.match(service, /soloMedico \? \(aviso && aviso === fraseSuMedico\(\) \? "" : soloSuMedicoHtml\(d\.profesionales\)\)\s+: quienesHtml\(d\.profesionales, PREFERRED_MEDICO\)/);
});

// J97: same opening time, the place that needs no order goes first.
test("equal next-opening rows put the one without an order first", () => {
  const listing = read("static/platform/listing.mjs");
  assert.match(listing, /return \(a\.orden \? 1 : 0\) - \(b\.orden \? 1 : 0\);/);
});

// J94: the general ultrasound guide says which preparation each part needs.
test("the general ultrasound guide tells each part's preparation apart", () => {
  for (const p of ["packs/example-town/estudios-preparacion.json", "packs/global/estudios-preparacion.json"]) {
    const e = JSON.parse(read(p)).estudios.find((x) => x.id === "ecografia-general");
    assert.ok(e, p);
    assert.match(e.ayuno.nota, /abdominal: 8 horas de ayuno/i, p);
    assert.match(e.ayuno.nota, /vejiga llena/, p);
  }
});

// J101: a cancel says what was cancelled, where the list puts the eyes.
test("a cancel says which turno was cancelled and for whom", () => {
  const src = read("static/platform/account-requests.mjs");
  const body = between(src, "function turnoQue(it)", "function mostrarAviso(");
  const texto = new Function("nombreServicio", "T", "turnoTexto", "turnoDt", body + "\nreturn cancelacionTexto;")(
    () => "Pediatría", T, (t) => (!t ? "" : typeof t === "string" ? "lunes 30, 14:00" : "martes 1, " + t.hora), (it) => it.turno_dt);
  // a pending request is told apart by the time it asked for
  assert.equal(texto({ estado: "pendiente", hold: { dia: "2026-12-01", hora: "10:00" }, paciente_vinculo: null }),
    "Cancelaste la solicitud de Pediatría: martes 1, 10:00.");
  assert.equal(texto({ estado: "pendiente", turno_pedido: "2026-11-30T14:00", paciente_vinculo: "hijo", paciente_nombre: "Tomás" }),
    "Cancelaste la solicitud de Pediatría para Tomás: lunes 30, 14:00.");
  // a notice whose reload drew no list is dropped, on both notice paths
  assert.equal((src.match(/Promise\.resolve\(load\(\)\)\.then\(mostrarAviso\);/g) || []).length, 2);
  assert.match(between(src, "function mostrarAviso(", "function avisoHtml("), /avisoLista = "";/);
  assert.equal(texto({ estado: "aprobada", turno_dt: "x", paciente_vinculo: "hijo", paciente_nombre: "Tomás" }),
    "Cancelaste el turno de Pediatría para Tomás: lunes 30, 14:00.");
  assert.equal(texto({ estado: "aprobada", turno_dt: "x", paciente_vinculo: null }),
    "Cancelaste el turno de Pediatría: lunes 30, 14:00.");
  assert.equal(texto({ estado: "pendiente", paciente_vinculo: "madre", paciente_nombre: "Rosa" }),
    "Cancelaste la solicitud de Pediatría para Rosa.");
  assert.equal(texto({ estado: "aprobada" }), "Cancelaste el turno de Pediatría.");
  // the notice is the cancelled turno's own (its waitlist line only when the server
  // confirmed it off, round 53 review R6), set right before the reload that shows it
  assert.match(src, /avisoLista = cancelacionTexto\((it|res\.aviso \? it : [^;]*)\);\s*Promise\.resolve\(load\(\)\)\.then\(mostrarAviso\);/);
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(read("locales/" + lang + "/account.mine.json"));
    for (const k of ["cancelled_request_what", "cancelled_turno_what", "what_for", "what_doctor", "what_when",
      "confirm_cancel_what", "confirm_cancel_request_what"]) {
      assert.ok(cat["account.mine.requests." + k], lang + " " + k);
    }
  }
});

// J102: on a phone every card line starts at the text's edge, the date
// right under the service.
test("the account card keeps one left edge on a phone", () => {
  const src = read("static/platform/appointment-card.mjs");
  assert.match(src, /var txt = '<div class="pt-txt"/);
  const phone = between(src, '"@container mt (max-width:640px){"', '"@container mt (max-width:420px){"');
  assert.ok(phone.includes(".pt-lead,.pt-txt{display:contents;}"), phone);
  assert.ok(phone.includes(".pt-txt>.pt-title{order:1;}"), phone);
  assert.ok(phone.includes(".pt-when{grid-column:2;order:2;"), phone);
  assert.ok(phone.includes(".pt-footer{margin-left:62px;}"), phone);
});
