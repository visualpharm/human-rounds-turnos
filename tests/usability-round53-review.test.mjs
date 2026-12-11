/* usability-round53-review.test.mjs — code review of usability round 53.

   R1 — the rows a key word joins to an empty first row (J1, sinTurnoNoTapa)
        obey the curated exclusions exactly as the main search does: a row
        that excludes a word of the query («PAP» covers «papanicolaou»), or a
        phrase the query says («fiebre con confusión»), never comes back.
   R2 — when the empty first row holds no word of the query whole, the key
        words are the words that say what the sentence asks for, never every
        word: the one who sent the patient («la pediatra dijo…») lifts no row.
   R3 — the joined rows never go above a row the query found: they follow
        every found row (round 26: a curated word leads only within its own
        score), the bookable ones at the first row's centre first among them.
   R4 — a cancel the server accepted, then a failed reload: the card is drawn
        cancelled AND first in «Cancelados» (it gets a local cancellation time
        when the server's is missing).
   R5 — a query of single letters finds no fewer rows than before round 53:
        a letter that is not the last word still never drops a row.
   R6 — «Ya no te avisamos…» only when the cancel's answer says the notice is
        off (`aviso_apagado`); without that, the confirmation says nothing of it.
   R7 — the fields of a row are prepared once per catalog, not per key word
        per keystroke.

   Rows: tests/fixtures/round53-pinamar.json (the live pinamar /api/services
   shape, build 6dd4925), a few of them with `proximo` changed in the test.

   Run:  node --test tests/usability-round53-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import { inicio } from "./fixtures/round29-home.mjs";
import { runtime, flush, storage } from "./lineage/runtime.mjs";
import { cardGlobals, CARD_WRAPPERS, fill } from "./lineage/appointment-card.mjs";
import { cardDom } from "./lineage/card-dom.mjs";

const DATA = JSON.parse(readFileSync(new URL("./fixtures/round53-pinamar.json", import.meta.url), "utf8"));
const NAMES = {
  "caps-valeria": "CAPS Valeria del Mar",
  "hospital-pinamar": "Hospital de Pinamar",
  "caps-ostende": "CAPS Ostende",
  "caps-pinamar": "CAPS Pinamar",
  "caps-integral-ostende": "Centro de Salud Integral de Ostende",
};
const conProximo = (cambios) => DATA.servicios.map((s) => (cambios[s.id] ? { ...s, proximo: cambios[s.id] } : s));
const cat = (SERV) => ({
  lang: "es", SERV, LINKS: [],
  CENT: [...new Set(SERV.map((s) => s.centro))].map((slug) => ({ slug, name: NAMES[slug] || slug.replace(/-/g, " "), animales: false })),
});
const C1 = "control ginecologico y papanicolaou en la salita de Valeria del Mar con turno";
const pos = (out, id) => out.indexOf("svc:" + id);
const campo = (s) => ({ principal: [s.nombre], resto: [s.categoria].concat(s.palabras || []),
  enteras: s.palabras || [], excluidas: s.palabras_excluidas || [] });
const fila = (id, centro, kind, palabras, excluidas) => ({ id, nombre: id, categoria: "", centro,
  proximo: kind === "habilita" ? { kind: "solicitud", habilita: { estado: "fecha" } } : { kind },
  palabras, palabras_excluidas: excluidas || [] });

test("R1: a row that excludes «PAP» never joins the c1 sentence that says «papanicolaou»", () => {
  const SERV = conProximo({});
  const anti = SERV.find((s) => s.id === "anticoncepcion-ostende");
  assert.ok(anti.palabras.includes("papanicolaou") && anti.palabras_excluidas.includes("PAP"), "the fixture's shape");
  // the main search drops it for that word
  assert.equal(S.buscar([anti], "papanicolaou", campo, "es").length, 0);
  const out = inicio(cat(SERV), C1);
  assert.equal(out[0], "svc:ginecologia", out.join(" | "));
  assert.ok(pos(out, "medicina-general-salud-de-la-mujer") > 0, out.join(" | "));
  assert.equal(pos(out, "anticoncepcion-ostende"), -1, out.join(" | "));
});

test("R1: a row that excludes a phrase the query says never joins it (a red-flag symptom stays off telemedicine)", () => {
  const top = fila("Pediatría", "c", "cerrado", ["fiebre"]);
  const tele = fila("Telemedicina", "c", "turno", ["fiebre", "tos"], ["fiebre con confusion"]);
  const q = "mi hijo tiene fiebre con confusion";
  assert.equal(S.buscar([tele], q, campo, "es").length, 0, "the main search drops it");
  const out = S.sinTurnoNoTapa([top], [top, tele], q, campo, "es");
  assert.deepEqual(out.map((r) => r.id), ["Pediatría"]);
  // the same row joins a sentence it does not exclude
  assert.deepEqual(S.sinTurnoNoTapa([top], [top, tele], "mi hijo tiene fiebre", campo, "es").map((r) => r.id),
    ["Pediatría", "Telemedicina"]);
});

test("R2: whoever sent the patient lifts no row when the empty first row holds no word whole", () => {
  const ofta = fila("Oftalmología", "c", "cerrado", ["problemas de la vista"]);
  const pedi = fila("Pediatría", "c", "turno", ["pediatra"]);
  const ocu = fila("Oculista", "c", "turno", ["vista"]);
  const q = "la pediatra dijo que necesita control de la vista";
  assert.deepEqual(S.derivacionDe(q, "es").origen, ["pediatra"], "«pediatra» is who sent her");
  const out = S.sinTurnoNoTapa([ofta], [ofta, pedi, ocu], q, campo, "es").map((r) => r.id);
  assert.equal(out.indexOf("Pediatría"), -1, out.join(" | "));
  // a word that says what she needs still joins its row
  assert.deepEqual(out, ["Oftalmología", "Oculista"]);
});

test("R3: a row joined by a curated word never goes above a row the query found with a better score", () => {
  // Pediatría at Valeria closed; Niño sano at Valeria (curated word «pediatria») bookable
  const SERV = conProximo({ "pediatria-valeria": { kind: "cerrado" }, "consultorio-nino-sano-valeria": { kind: "turno" } });
  const out = inicio(cat(SERV), "pediatria fiebre");
  assert.equal(out[0], "svc:pediatria-valeria", out.join(" | "));
  const sano = pos(out, "consultorio-nino-sano-valeria");
  assert.ok(sano > 0, out.join(" | "));
  // Pediatría at Ostende holds both words in its name and words: it stays above
  assert.ok(pos(out, "pediatria-ostende") > 0 && pos(out, "pediatria-ostende") < sano, out.join(" | "));
  // and so does every row the query itself found
  const campoServicio = (s) => ({ principal: [s.nombre], resto: [s.categoria, s.horario].concat(s.palabras || []),
    enteras: s.palabras || [], excluidas: s.palabras_excluidas || [] });
  const hallados = S.buscar(SERV, "pediatria fiebre", campoServicio, "es");
  const juntados = S.sinTurnoNoTapa(hallados, SERV, "pediatria fiebre", campoServicio, "es");
  assert.deepEqual(juntados.slice(0, hallados.length), hallados);
});

test("R3: with only the empty first row found, the bookable rows at its centre still come right after it (J1)", () => {
  const out = inicio(cat(conProximo({})), C1);
  const mujer = pos(out, "medicina-general-salud-de-la-mujer");
  assert.ok(mujer > 0, out.join(" | "));
  out.slice(1, mujer).forEach((x) => {
    const r = DATA.servicios.find((s) => "svc:" + s.id === x);
    assert.equal(r.centro, "caps-valeria", x);
  });
});

test("R5: a query of single letters finds as many rows as its last letter alone, as before round 53", () => {
  const SERV = DATA.servicios;
  const n = (q) => S.buscar(SERV, q, campo, "es").length;
  assert.equal(n("b c"), n("c"));
  assert.equal(n("e g"), n("g"));
  assert.equal(n("i u"), n("u"));
  // measured on this fixture with the search of build 6dd4925 (before round 53): 20
  assert.equal(n("d i u"), 20);
  // and J2 holds: a letter beside a longer word, last or not, drops nothing
  assert.equal(n("hepatitis b"), n("hepatitis"));
  assert.equal(n("b hepatitis"), n("hepatitis"));
});

test("R7: sinTurnoNoTapa prepares each row's fields once, whatever the number of key words, and reuses them", () => {
  const top = fila("Ginecología", "c", "cerrado", ["ginecologo", "papanicolaou", "control ginecologico"]);
  const otras = Array.from({ length: 40 }, (_, i) => fila("Fila" + i, "c", "turno", ["otra" + i, i === 3 ? "papanicolaou" : "nada"]));
  const todas = [top].concat(otras);
  let llamadas = 0;
  const contado = (r) => { llamadas++; return campo(r); };
  const q = "ginecologo control papanicolaou colposcopia valeria salita";
  const out = S.sinTurnoNoTapa([top], todas, q, contado, "es");
  assert.deepEqual(out.map((r) => r.id), ["Ginecología", "Fila3"]);
  // one read of each row's fields per call, never one per key word
  assert.ok(llamadas <= todas.length * 2, "getCampos called " + llamadas + " times for " + todas.length + " rows");
  const prep = S.camposPreparados;
  assert.equal(typeof prep, "function", "the cache is exported");
  // the same row read again with unchanged fields is the same prepared object
  assert.ok(prep(otras[0], campo) === prep(otras[0], campo));
  // a field that changed is prepared anew
  const cambiada = { ...otras[1] };
  const antes = prep(cambiada, campo);
  cambiada.palabras = ["distinta"];
  assert.ok(prep(cambiada, campo) !== antes);
  assert.ok(prep(cambiada, campo).rt.includes("distinta"));
});

/* «Mis turnos» — the production list, cards, cancel and reload, run in a VM (as round 52's review). */
const file = "static/platform/account-requests.mjs";
const A = { id: "a", estado: "aprobada", servicio_id: "Odontología", turno_dt: "2027-03-10T09:00:00-03:00", turno_pasado: false };
const B = { id: "b", estado: "aprobada", servicio_id: "Pediatría", turno_dt: "2027-03-12T10:00:00-03:00", turno_pasado: false };
const VIEJA = { id: "v", estado: "cancelada", servicio_id: "Cardiología", turno_dt: "2027-01-05T09:00:00-03:00",
  turno_pasado: false, cancelada_por: "paciente", cancelada_en: "2026-12-01T10:00:00-03:00" };

function account(items, server) {
  const doc = {};
  const host = cardDom(doc);
  doc.body = host;
  doc.activeElement = host;
  host.style = {};
  host.setAttribute("data-embedded", "1");
  const requests = [];
  const c = runtime(file, ["renderList", "wireCards", "avisoHtml", "cancelConfirmHtml", "turnoQue", "cancelacionTexto",
    "mostrarAviso", "renderLoadError", "load", ...CARD_WRAPPERS], {
    T: fill, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, renderLogin() {}, waitlistUi() {}, openInterviewSide() {},
    titleRowHtml: () => '<div class="mt-titlerow"><h1 class="mt-h1">Mis turnos</h1></div>',
    ...cardGlobals({ T: fill, esc: String, serviceName: (it) => it.servicio_id, centers: {} }),
    nombreServicio: (it) => it.servicio_id, esc: String,
    nombresQueFaltan: () => Promise.resolve(), timers: new Set(), NOMBRES_ESPERA_MS: 1200, setTimeout, clearTimeout,
    console: { error() {} },
    window: { sessionStorage: storage(), location: { search: "" } },
    document: { createElement: (tag) => { const box = cardDom(doc); box.innerHTML = "<" + tag + "></" + tag + ">"; return box.children[0]; } },
    fetch: async (url, options) => {
      requests.push(((options && options.method) || "GET") + " " + url);
      const answer = server.shift();
      if (answer instanceof Error) throw answer;
      const [status, body] = answer;
      return new Response(JSON.stringify(body), { status });
    },
  }, 'var avisoLista = ""; var lastItems = null; var lecturaN = 0; var canceladoAqui = null; var listaMixta = false;');
  c.renderList(items);
  return { c, host, doc, requests };
}
const card = (host, id) => host.querySelector(".req-list").children.find((n) => n.getAttribute("id") === "turno-" + id) || null;
async function cancel(p, id) {
  const btn = card(p.host, id).querySelector("[data-cancel]");
  btn.parentElement = btn.parent;
  btn.emit("click", {});
  card(p.host, id).querySelector("[data-si]").emit("click", {});
  for (let i = 0; i < 8; i++) await flush();
}

test("R4: a cancel the server accepted, then a failed reload: the card leads «Cancelados», above an older cancellation", async () => {
  const p = account([A, B, VIEJA], [[200, { ok: true }], [502, { error: "bad_gateway" }]]);
  await cancel(p, "b");
  assert.deepEqual(p.requests, ["POST /api/requests/b/cancel", "GET /api/requests"]);
  assert.ok(p.host.querySelector(".mt-recarga"), "the reload failed");
  const html = p.host.innerHTML;
  const desde = html.indexOf("Cancelados</h2>");
  assert.ok(desde >= 0, html);
  const grupo = html.slice(desde);
  const at = (s) => grupo.indexOf(s);
  assert.ok(at("Pediatría") > 0 && at("Pediatría") < at("Cardiología"),
    "the turno just cancelled comes first in «Cancelados»: " + grupo.replace(/<[^>]+>/g, " ").replace(/\s+/g, " "));
});

test("R6: «Ya no te avisamos…» only when the cancel's answer says the notice is off", async () => {
  const conAviso = { ...A, lista_espera_activo: true };
  const linea = /Ya no te avisamos si se libera un turno antes/;
  const answers = [
    [{ ok: true, aviso_apagado: true }, true],
    [{ ok: true, aviso_apagado: false }, false],
    [{ ok: true }, false],
  ];
  for (const [body, dice] of answers) {
    const p = account([conAviso, B], [[200, body], [200, [{ ...conAviso, estado: "cancelada", cancelada_por: "paciente" }, B]]]);
    await cancel(p, "a");
    const aviso = p.host.querySelector(".mt-aviso").innerHTML;
    assert.match(aviso, /Cancelaste el turno de Odontología/);
    if (dice) assert.match(aviso, linea, JSON.stringify(body));
    else assert.doesNotMatch(aviso, linea, JSON.stringify(body));
  }
  // a turno without the notice on never says it, whatever the answer
  const p = account([A, B], [[200, { ok: true, aviso_apagado: true }], [200, [{ ...A, estado: "cancelada" }, B]]]);
  await cancel(p, "a");
  assert.doesNotMatch(p.host.querySelector(".mt-aviso").innerHTML, linea);
});
