/* usability-round48-prep.test.mjs — usability round 48, J2 + J5 in the
   browser (prep.mjs), twin of tests/test_usability_round48_prep.py.

   J2 (pinamar c2): the service's own minutes win whatever verb its text uses
   («orden de llegada: vení 30 minutos antes»); a time of another sentence
   never touches a guide line (review R5).
   J5 (demo c6): a turno for another person names whose DNI in «Qué llevar»,
   «DNI de Benjamín y el tuyo»; the wizard's receipt passes the name
   (service.mjs paraQuien).

   Run:  node --test tests/usability-round48-prep.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as P from "../static/platform/prep.mjs";

const CONSULTA = {
  id: "consulta-medica", nombre: "Consulta médica",
  traer: ["Estudios anteriores"],
  antes: ["Anotá dos o tres preguntas.", "Llegá 10 minutos antes."],
  ayuno: { required: false },
};
const C2 = {
  id: "medicina-general-centro-cultural-ostende", nombre: "Medicina general - Demanda espontánea", modo: "walkin",
  descripcion: "Atención por orden de llegada: vení 30 minutos antes y anotate en la admisión del CAPS Ostende. "
    + "Consulta de medicina general para adultos.",
};

test("J2: the c2 description's minutes win over the guide's", () => {
  const antes = P.antes(P.paraModo(CONSULTA, "walkin", C2));
  assert.ok(antes.includes("Llegá 30 minutos antes."), antes.join(" | "));
  assert.ok(!antes.includes("Llegá 10 minutos antes."));
  assert.ok(antes.includes("Anotá dos o tres preguntas."));
});

test("J2: a time of another sentence is not the arrival time (R5)", () => {
  const svc = { ...C2, descripcion: "Atención por orden de llegada. Turnos cada 20 minutos de lunes a viernes." };
  assert.deepEqual(P.antes(P.paraModo({ antes: ["Llegá 15 minutos de anticipación."] }, "walkin", svc)),
    ["Llegá 15 minutos de anticipación."]);
});

const FONO = { id: "fonoaudiologia", nombre: "Fonoaudiología", modo: "solicitud" };

test("J5: a turno for someone else names whose DNI, once", () => {
  const guias = P.paraLista([{ ...CONSULTA, traer: ["DNI", "Estudios anteriores"] }], "solicitud", FONO, "Benjamín");
  assert.deepEqual(P.traer(guias[0]), ["DNI de Benjamín y el tuyo", "Estudios anteriores"]);
});

test("J5: the holder's own turno still says Tu DNI", () => {
  assert.deepEqual(P.traer(P.paraLista([CONSULTA], "solicitud", FONO)[0]), ["Tu DNI", "Estudios anteriores"]);
  assert.deepEqual(P.traer(P.paraLista([CONSULTA], "solicitud", FONO, "")[0]), ["Tu DNI", "Estudios anteriores"]);
});

test("J5: the wizard's receipt passes the person's given name", () => {
  const src = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
  assert.match(src, /Prep\.paraLista\(prepEntries, servicio && servicio\.modo, servicio, paraQuien\(\)\)/);
});
