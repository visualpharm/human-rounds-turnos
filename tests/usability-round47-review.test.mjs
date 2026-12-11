/* usability-round47-review.test.mjs — code review of usability round 47, the
   browser side (the server side is tests/test_usability_round47_review.py).

   R1 + R5: the guide's own arrival line says the service's number («Llegá
   30 minutos antes.») instead of going, and only the same clause counts.
   R4: on the dog's castration only a line naming the cat goes.
   R6: «Tu DNI» once per list of guides (Prep.paraLista, the wizard's
   receipt), none for a service the catalog does not know.
   R3: a cancelled request with no date is history, never «Cancelados».
   R7: a short search naming the family («medicina general») keeps its
   qualified rows, after the plain ones; the walk-in rows stay in a UI whose
   walk-in label is not Spanish.

   Run:  node --test tests/usability-round47-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import * as P from "../static/platform/prep.mjs";
import * as I18n from "../static/platform/i18n.mjs";
import { runtime } from "./lineage/runtime.mjs";
import { cardGlobals, CARD_WRAPPERS } from "./lineage/appointment-card.mjs";
import { inicio } from "./fixtures/round29-home.mjs";

const raiz = new URL("../", import.meta.url);
const plano = (v) => JSON.parse(JSON.stringify(v));

const CONSULTA = {
  id: "consulta-medica", nombre: "Consulta médica", traer: ["Tu DNI", "Estudios anteriores"],
  antes: ["Anotá dos o tres preguntas.", "Llegá 10 minutos antes."], ayuno: { required: false },
};
const GP_WALKIN = {
  id: "medicina-general-centro-cultural-ostende", nombre: "Medicina general - Demanda espontánea", modo: "walkin",
  descripcion: "Turnos por orden de llegada 30 minutos antes de anota en admsion de Caps ostende.",
};
const CASTRACION = {
  id: "castracion-animal", nombre: "Castración / esterilización de perros y gatos (control del postoperatorio)",
  animales: true, traer: ["Al gato, contenido: en una caja transportadora.", "Una manta."],
  antes: ["Esterilización: ayuno de sólidos de 8 horas.", "El día del turno, llegá puntual."],
};
const PERRO = { id: "castracion-perro-zoonosis", nombre: "Castración de perro", modo: "solicitud", especie: "perro" };
const ECO = { id: "eco", nombre: "Ecografía", traer: ["La orden médica"], antes: ["Vejiga llena."] };
const LAB = { id: "lab", nombre: "Laboratorio", traer: ["El frasco"], antes: ["Ayuno de 8 horas."] };
const IMAGENES = { id: "imagenes", nombre: "Imágenes", modo: "solicitud_con_orden" };

const antesCon = (linea, svc) => plano(P.antes(P.paraModo({ antes: [linea] }, "solicitud", Object.assign({}, GP_WALKIN, svc))));

test("R1: the guide's arrival line says the service's 30 minutes", () => {
  const antes = P.antes(P.paraModo(CONSULTA, "walkin", GP_WALKIN));
  assert.ok(antes.includes("Llegá 30 minutos antes."), antes.join(" | "));
  assert.ok(!antes.includes("Llegá 10 minutos antes."), antes.join(" | "));
});

test("R5: another clause of the service never touches a guide line", () => {
  assert.deepEqual(antesCon("Llegá 15 minutos de anticipación.", { descripcion: "Turnos cada 20 minutos de lunes a viernes." }),
    ["Llegá 15 minutos de anticipación."]);
  assert.deepEqual(antesCon("No comas 8 horas antes.", { nota: "Podés tomar agua 2 horas antes" }), ["No comas 8 horas antes."]);
  assert.deepEqual(antesCon("Ayuná 8 horas antes.", { nota: "Podés tomar agua 2 horas antes" }), ["Ayuná 8 horas antes."]);
});

test("R4: the dog keeps every line that names no cat", () => {
  const e = P.paraModo(CASTRACION, "solicitud", PERRO);
  assert.deepEqual(plano(P.antes(e)), CASTRACION.antes);
  assert.deepEqual(plano(P.traer(e)), ["Tu DNI", "Una manta."]);
});

test("R6: one «Tu DNI» for two studies, none for a service the catalog does not know", () => {
  const lista = P.paraLista([ECO, LAB], "solicitud_con_orden", IMAGENES);
  assert.equal(lista.reduce((n, e) => n + P.traer(e).filter((x) => x === "Tu DNI").length, 0), 1);
  assert.ok(!P.paraLista([ECO], "", {}).some((e) => P.traer(e).includes("Tu DNI")));
});

test("R1-R6: prep.mjs and prep_model.py read a list of guides the same way", () => {
  const servicios = [GP_WALKIN, PERRO, IMAGENES, {}, Object.assign({}, GP_WALKIN, { nota: "Podés tomar agua 2 horas antes" })];
  const listas = [[CONSULTA], [CASTRACION], [ECO, LAB], [CONSULTA, ECO], [{ antes: ["No comas 8 horas antes."] }]];
  const py = spawnSync("python3", ["-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(new URL(".", raiz).pathname)})
from app.modules.turnos import prep_model
d = json.loads(sys.stdin.read())
print(json.dumps([[prep_model.para_lista(l, s.get("modo"), s) for s in d["s"]] for l in d["l"]], ensure_ascii=False))
`], { encoding: "utf8", input: JSON.stringify({ s: servicios, l: listas }) });
  assert.equal(py.status, 0, py.stderr);
  assert.deepEqual(plano(listas.map((l) => servicios.map((s) => P.paraLista(l, s.modo, s)))), JSON.parse(py.stdout));
});

test("R6: the wizard's receipt reads its guides as one list", () => {
  const src = readFileSync(new URL("app/modules/turnos/service.mjs", raiz), "utf8");
  // (round 48 J5 and its review, N3: plus whose turno it is, paraQuien(), required)
  assert.match(src, /Prep\.paraLista\(prepEntries, servicio && servicio\.modo, servicio, paraQuien\(\)\)/);
});

/* R3 — Mis turnos */
const TODAY = "2026-12-05";
const Dates = {
  hoyIsoInstalacion: () => TODAY,
  paredInstalacion: (iso) => { const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(String(iso)); return m ? { dia: m[1], hora: m[2] } : null; },
  pasada: (dia) => (dia === TODAY ? "Hoy" : "día " + dia),
  delServidor: (iso) => "cuando " + String(iso).slice(0, 16),
  amigable: (d, h) => d + (h ? " " + h : ""),
};
function lista(items) {
  let html = "";
  const host = { style: {}, getAttribute: () => true, querySelectorAll: () => [],
    get innerHTML() { return html; }, set innerHTML(v) { html = v; } };
  const T = (_key, vars, fallback) => String(fallback).replace(/\{(\w+)\}/g, (_, name) => vars?.[name] ?? "");
  const c = runtime("static/platform/account-requests.mjs", ["renderList", "wireCards", "avisoHtml", ...CARD_WRAPPERS], {
    T, host, alive: () => true, injectCardsStyle() {}, renderFeed() {}, titleRowHtml: () => "<h1>Mis turnos</h1>",
    ...cardGlobals({ T, dates: Dates, prep: null, esc: String, serviceName: (it) => it.servicio_id,
      centers: { hospital: { name: "Hospital", address: "Av. Shaw 250" } } }),
    nombreServicio: (it) => it.servicio_id, esc: String,
  }, 'var avisoLista = ""; var lastItems = null;');
  c.renderList(items);
  return html;
}

test("R3: a cancelled request with no date goes under «Anteriores», never «Cancelados»", () => {
  const html = lista([
    { id: "s", estado: "cancelada", servicio_id: "SinFecha", turno_pasado: false, cancelada_por: "paciente" },
    { id: "d", estado: "aprobada", servicio_id: "Viejo", turno_dt: "2026-10-02T10:00:00-03:00", turno_pasado: true },
  ]);
  assert.doesNotMatch(html, /Cancelados<\/h2>/);
  assert.ok(html.indexOf("Anteriores</h2>") >= 0 && html.indexOf("Anteriores</h2>") < html.indexOf("SinFecha"), html);
});

/* R7 — search */
const DATA = JSON.parse(readFileSync(new URL("./fixtures/round47-pinamar.json", import.meta.url), "utf8"));
const CAT = { lang: "es", SERV: DATA.servicios, LINKS: [], CENT: DATA.centros };
const PLANAS = ["svc:medicina-general-valeria", "svc:medicina-general-ostende", "svc:medicina-general-pinamar"];
const CALIFICADAS = ["svc:medicina-general-diabetes", "svc:medicina-general-salud-de-la-mujer"];

test("R7: «medicina general» keeps the family's qualified rows, after its plain rows", () => {
  const filas = inicio(CAT, "medicina general");
  const ultimaPlana = Math.max(...PLANAS.map((id) => filas.indexOf(id)));
  PLANAS.forEach((id) => assert.ok(filas.indexOf(id) !== -1, id + " — " + filas.join(" ")));
  CALIFICADAS.forEach((id) => {
    const i = filas.indexOf(id);
    assert.ok(i > ultimaPlana, id + " — " + filas.join(" "));
  });
});

test("R7: in an English UI the GP walk-in still heads the adult GP sentence", () => {
  const C2 = "necesito un medico de adultos sin turno para renovar la receta de las pastillas de la presion, puedo ir por la tarde despues de las 14 porque a la mañana trabajo en el super";
  I18n.setCatalog({ "page.group.walkin": "No appointment — walk in" }, "en");
  try {
    const filas = inicio(CAT, C2);
    assert.equal(filas[0], "svc:medicina-general-centro-cultural-ostende", filas.join(" "));
  } finally {
    I18n.setCatalog({}, "es");
  }
});
