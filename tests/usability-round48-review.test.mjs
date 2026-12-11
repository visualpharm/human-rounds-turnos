/* usability-round48-review.test.mjs — code review of usability round 48 in the
   browser (prep.mjs, service.mjs), twin of tests/test_usability_round48_review.py.

   R1: the service's arrival minutes are matched clause by clause; across a
       colon a number leans on a heading clause with no number of its own.
       The water hours never become the fasting hours.
   R2: on a turno for another person the guide's DNI-only line goes whatever
       its wording or language; a DNI line that says more stays and does not
       hide whose DNI.
   N1: one name source: prep.mjs paraQuien and send._para_quien give the same
       given name (or none) for the same turno.
   N2: one folding: prep.mjs and prep_model.py read the same guides the same
       way in every language, non-Latin scripts included.
   N3: the wizard passes who the turno is for (the three older pins again
       require paraQuien()).

   Run:  node --test tests/usability-round48-review.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import * as P from "../static/platform/prep.mjs";
import * as I18n from "../static/platform/i18n.mjs";

const raiz = new URL("../", import.meta.url);
// the country block format.mjs reads (the server injects it on a page), from
// the same file format.py reads
globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("packs/ar/country.json", raiz), "utf8")).phone;
const F = await import("../static/platform/format.mjs");
const catalogo = (lang) => Object.assign({},
  JSON.parse(readFileSync(new URL(`locales/${lang}/upload.json`, raiz), "utf8")));
const conIdioma = (lang, fn) => {
  I18n.setCatalog(lang ? catalogo(lang) : {}, lang || "es");
  try { return fn(); } finally { I18n.setCatalog({}, "es"); }
};

const SVC = { id: "laboratorio-r48", nombre: "Laboratorio", modo: "solicitud" };
const FONO = { id: "fonoaudiologia", nombre: "Fonoaudiología", modo: "solicitud" };
const PASAPORTE_RU = "\u041f\u0430\u0441\u043f\u043e\u0440\u0442 \u0438\u043b\u0438 DNI";
const DNI_JA = "DNI（身分証明書）";
const antes = (e, svc) => P.antes(P.paraModo(e, svc.modo, svc));
const traer = (entradas, para, svc = FONO) =>
  P.paraLista(entradas, svc.modo, svc, para).flatMap((e) => P.traer(e));
const plano = (x) => JSON.parse(JSON.stringify(x));

test("R1: the water hours never become the fasting hours", () => {
  const svc = { ...SVC, descripcion: "Ayuno de 8 horas; podés tomar agua hasta 2 horas antes del estudio." };
  assert.deepEqual(antes({ antes: ["Ayuná 8 horas antes."] }, svc), ["Ayuná 8 horas antes."]);
});

test("R1: a listed clause is not the arrival time", () => {
  const svc = { ...SVC, modo: "walkin", descripcion: "Atención por orden de llegada, turnos cada 20 minutos de lunes a viernes." };
  assert.deepEqual(antes({ antes: ["Llegá 15 minutos de anticipación."] }, svc), ["Llegá 15 minutos de anticipación."]);
});

test("R1: the heading clause before a colon still counts, unless it has its own number", () => {
  const c2 = { ...SVC, modo: "walkin", descripcion: "Atención por orden de llegada: vení 30 minutos antes." };
  assert.deepEqual(antes({ antes: ["Llegá 10 minutos antes."] }, c2), ["Llegá 30 minutos antes."]);
  const otra = { ...SVC, modo: "walkin", descripcion: "Llegada 8 horas: turnos cada 20 minutos de lunes." };
  assert.deepEqual(antes({ antes: ["Llegá 15 minutos de anticipación."] }, otra), ["Llegá 15 minutos de anticipación."]);
});

test("R2: an English DNI-only line goes for the named one", () => {
  for (const linea of ["DNI (national ID card)", "Your DNI (national ID card)"]) {
    const t = conIdioma("en", () => traer([{ traer: [linea, "Previous studies"] }], "Hijo"));
    assert.deepEqual(t, ["Hijo's ID (DNI) and yours", "Previous studies"], linea);
  }
});

test("R2: a DNI line that says more stays, the named line first", () => {
  const linea = "DNI del chico o partida de nacimiento";
  assert.deepEqual(traer([{ traer: [linea, "Carnet de vacunas"] }], "Hijo"), ["DNI de Hijo y el tuyo", linea, "Carnet de vacunas"]);
  const ru = conIdioma("ru", () => traer([{ traer: [PASAPORTE_RU, "X"] }], "Hijo"));
  assert.ok(ru.includes(PASAPORTE_RU), ru.join(" | "));
  assert.equal(ru.length, 3);
});

// --- N2: prep.mjs and prep_model.py, the same guides in every language -------
const LISTAS = [
  [{ traer: ["DNI", "X"] }],
  [{ traer: ["DNI (national ID card)", "Previous studies"] }],
  [{ traer: ["Your DNI (national ID card)", "Previous studies"] }],
  [{ traer: [DNI_JA, "X"] }],
  [{ traer: [PASAPORTE_RU, "X"] }],
  [{ traer: ["DNI del chico o partida de nacimiento", "X"] }],
  [{ traer: ["Tu DNI.", "X"] }, { traer: ["Y"] }],
];
const SERVICIOS = [FONO, { ...SVC, modo: "walkin", descripcion: "Ayuno de 8 horas; podés tomar agua hasta 2 horas antes del estudio." }];

for (const lang of ["es", "en", "ja", "ru", "zh"]) {
  test(`N2: prep.mjs and prep_model.py read the same guides the same way (${lang})`, () => {
    const py = spawnSync("python3", ["-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(new URL(".", raiz).pathname)})
from app.modules.turnos import prep_model
d = json.loads(sys.stdin.read())
lang = d["lang"] if d["lang"] != "es" else None
print(json.dumps([[[prep_model.para_lista(l, s.get("modo"), s, lang, para=p) for p in ("", "Hijo")] for s in d["s"]] for l in d["l"]], ensure_ascii=False))
`], { encoding: "utf8", input: JSON.stringify({ s: SERVICIOS, l: LISTAS, lang }) });
    assert.equal(py.status, 0, py.stderr);
    const js = conIdioma(lang === "es" ? "" : lang, () =>
      LISTAS.map((l) => SERVICIOS.map((s) => ["", "Hijo"].map((p) => P.paraLista(l, s.modo, s, p)))));
    assert.deepEqual(plano(js), JSON.parse(py.stdout));
  });
}

// --- N1: one name source ------------------------------------------------------
const FILAS = [
  { dni: "90000002", solicitante_dni: "90000001", nombre: "Hijo", apellido: "Prueba" },
  { dni: "90000002", solicitante_dni: "90000001", nombre: "", apellido: "Pérez" },
  { dni: "90000002", solicitante_dni: "90000001", nombre: "BENJAMÍN TOMÁS", apellido: "PÉREZ" },
  { dni: "12.345.678", solicitante_dni: "12345678", nombre: "Ana", apellido: "Prueba" },
  { dni: "90000002", solicitante_dni: "", nombre: "Ana", apellido: "Prueba" },
];

test("N1: the wizard and the mail take the same name for the same turno", () => {
  const py = spawnSync("python3", ["-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(new URL(".", raiz).pathname)})
from app.notifications import send
print(json.dumps([send._para_quien(r) for r in json.loads(sys.stdin.read())], ensure_ascii=False))
`], { encoding: "utf8", input: JSON.stringify(FILAS) });
  assert.equal(py.status, 0, py.stderr);
  const js = FILAS.map((r) => P.paraQuien({ dni: r.dni, nombre: r.nombre, apellido: r.apellido }, r.solicitante_dni, F.nombre));
  assert.deepEqual(js, JSON.parse(py.stdout));
  assert.deepEqual(js, ["Hijo", "", "Benjamín", "", ""]);
});

test("N1 + N3: the wizard's receipt passes who the turno is for, through the one helper", () => {
  const src = readFileSync(new URL("app/modules/turnos/service.mjs", raiz), "utf8");
  assert.match(src, /Prep\.paraLista\(prepEntries, servicio && servicio\.modo, servicio, paraQuien\(\)\)/);
  assert.match(src, /Prep\.paraQuien\(/);
});
