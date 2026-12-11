/* usability-round47-prep.test.mjs — usability round 47, J3 + J4: a guide
   read for ONE service, in the browser (prep.mjs) exactly as on the server
   (prep_model.py; the Python side is tests/test_usability_round47_prep.py).

   J3: the service's own arrival time («30 minutos antes» in its description)
   wins over the guide's one-clause default «Llegá 10 minutos antes.».
   J4: on the dog's castration the cat-carrier line goes, on the cat's it
   stays, and «Qué llevar» starts with «Tu DNI». The wizard passes its
   service to Prep.paraModo (one guide) and Prep.paraLista (the receipt).

   Run:  node --test tests/usability-round47-prep.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import * as P from "../static/platform/prep.mjs";

const raiz = new URL("../", import.meta.url);
const plano = (v) => JSON.parse(JSON.stringify(v));
const GLOBAL = JSON.parse(readFileSync(new URL("packs/global/estudios-preparacion.json", raiz), "utf8")).estudios;
const CONSULTA = GLOBAL.find((g) => g.id === "consulta-medica");

const GP_WALKIN = {
  id: "medicina-general-centro-cultural-ostende", nombre: "Medicina general - Demanda espontánea", modo: "walkin",
  descripcion: "Turnos por orden de llegada 30 minutos antes de anota en admsion de Caps ostende.",
};
const CASTRACION = {
  id: "castracion-animal", nombre: "Castración de perro o gato", animales: true,
  ayuno: { required: true, horas: null, nota: "Preguntá a Zoonosis cuántas horas de ayuno." },
  traer: ["Al gato, contenido: en una caja transportadora, una mochila o un bolso con cierre. Nunca en brazos."],
  antes: ["Se castra desde los 6 meses de edad, aproximadamente; los gatos machos, desde los 8 meses."],
};
const PERRO = { id: "castracion-perro-zoonosis", nombre: "Castración de perro", modo: "solicitud", especie: "perro",
  cartel: "Pedí el turno en línea y elegí a tu animal. Se atiende de lunes a viernes de 9 a 13 h." };
const GATO = Object.assign({}, PERRO, { id: "castracion-gato-zoonosis", nombre: "Castración de gato", especie: "gato" });

test("J3: the walk-in's own 30 minutes wins over the guide's «Llegá 10 minutos antes.»", () => {
  assert.ok(P.antes(CONSULTA).includes("Llegá 10 minutos antes."), "the global guide still says it");
  const e = P.paraModo(CONSULTA, "walkin", GP_WALKIN);
  assert.ok(!P.antes(e).includes("Llegá 10 minutos antes."), P.antes(e).join(" | "));
  assert.ok(P.antes(P.paraModo(CONSULTA, "walkin")).includes("Llegá 10 minutos antes."));
});

test("J4: the dog's castration lists the DNI and no cat line; the cat's keeps it", () => {
  assert.deepEqual(plano(P.traer(P.paraModo(CASTRACION, "solicitud", PERRO))), ["Tu DNI"]);
  assert.deepEqual(plano(P.traer(P.paraModo(CASTRACION, "solicitud", GATO))), ["Tu DNI"].concat(CASTRACION.traer));
  const una = P.paraModo(CASTRACION, "solicitud", GATO);
  assert.deepEqual(plano(P.paraModo(una, "solicitud", GATO)), plano(una));
});

test("J3 + J4: prep.mjs and prep_model.py read every global guide for a service the same way", () => {
  const servicios = [GP_WALKIN, PERRO, GATO, { nombre: "Ecografía", descripcion: "Llegá 15 minutos antes." }];
  const entradas = GLOBAL.concat([CASTRACION]);
  const py = spawnSync("python3", ["-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(new URL(".", raiz).pathname)})
from app.modules.turnos import prep_model
datos = json.loads(sys.stdin.read())
print(json.dumps([[prep_model.para_modo(e, s.get("modo"), s) for s in datos["s"]] for e in datos["e"]], ensure_ascii=False))
`], { encoding: "utf8", input: JSON.stringify({ s: servicios, e: entradas }) });
  assert.equal(py.status, 0, py.stderr);
  assert.deepEqual(plano(entradas.map((e) => servicios.map((s) => P.paraModo(e, s.modo, s)))), JSON.parse(py.stdout));
});

test("the wizard reads both of its guide cards for its own service", () => {
  const src = readFileSync(new URL("app/modules/turnos/service.mjs", raiz), "utf8");
  assert.match(src, /Prep\.paraModo\(entry, servicio && servicio\.modo, servicio\)/);
  // the receipt's guides as one list: one «Tu DNI» (code review of round 47, R6)
  // (round 48 J5 and its review, N3: plus whose turno it is, paraQuien(), required)
  assert.match(src, /Prep\.paraLista\(prepEntries, servicio && servicio\.modo, servicio, paraQuien\(\)\)/);
});
