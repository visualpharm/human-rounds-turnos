/* Un subtipo de grupo se lista por el subtipo: format.mjs y format.py lo calculan igual. */
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";

import { readFileSync } from "node:fs";

globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("../packs/ar/country.json", import.meta.url), "utf8")).phone;
const F = await import("../static/platform/format.mjs");

const LISTA = [
  { id: "a", nombre: "Medicina general", grupo: "Medicina general", centro: "ostende" },
  { id: "b", nombre: "Medicina General - Anticoncepción", grupo: "Medicina general", variante: "Anticoncepción", centro: "ostende" },
  { id: "c", nombre: "Medicina general - Demanda espontánea", grupo: "Medicina general", variante: "Demanda espontánea", centro: "ostende" },
  { id: "d", nombre: "Pediatría: Demanda espontánea", grupo: "Pediatría", variante: "Demanda  espontánea", centro: "ostende" },
  { id: "e", nombre: "Psicología Infantil (Admisión)", grupo: "Psicología", variante: "Infantil", centro: "valeria" },
  { id: "f", nombre: "Psiquiatría infantil", grupo: "Psiquiatría", variante: "Infantil", centro: "valeria" },
  { id: "g", nombre: "Medicina General - Anticoncepción", grupo: "Medicina general", variante: "Anticoncepción", centro: "valeria" },
  { id: "h", nombre: "Ecografía", centro: "ostende" },
];

test("el subtipo reemplaza al nombre compuesto; choques del mismo centro conservan el nombre completo", () => {
  const out = F.serviceShortNames(LISTA);
  assert.equal(out.a, "Medicina general");
  assert.equal(out.b, "Anticoncepción");
  assert.equal(out.g, "Anticoncepción", "otro centro: no choca");
  assert.equal(out.c, "Medicina general - Demanda espontánea", "mismo centro y mismo subtipo en dos grupos");
  assert.equal(out.d, "Pediatría: Demanda espontánea");
  assert.equal(out.e, "Psicología Infantil (Admisión)");
  assert.equal(out.f, "Psiquiatría infantil");
  assert.equal(out.h, "Ecografía");
});

test("format.mjs y format.py nombran igual los servicios de un grupo", () => {
  const py = spawnSync("python3", ["-I", "-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(new URL("..", import.meta.url).pathname)})
from app.core import format
print(json.dumps(format.service_short_names(json.loads(sys.argv[1]))))
`, JSON.stringify(LISTA)], { encoding: "utf8" });
  assert.equal(py.status, 0, py.stderr);
  assert.deepEqual(JSON.parse(py.stdout), F.serviceShortNames(LISTA));
});
