/* animal-form.test.mjs — the one form of an animal (booking wizard + «Mis animales»), Ivan 2026-11-28.

   Species as big buttons with the dog and cat icons; «Peso [__] kg» on one line with «No sé»; without
   the weight, the height at the withers with its picture; without the height, Chico/Mediano/Grande,
   which becomes a height the server already takes. «Raza (si la sabés)». A cancelled request repeated
   with the same data shows once in «Mis turnos».

   Run:  node --test tests/animal-form.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as F from "../static/platform/animal-form.mjs";
import * as Tiles from "../static/platform/choice-tiles.mjs";

const T = (_k, _v, fallback) => fallback;
const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");

/* A host whose querySelector answers the few selectors read() asks, from a plain map. */
function host(fields) {
  return {
    querySelector(sel) {
      const radio = sel.match(/^input\[name="([^"]+)"\]:checked$/);
      if (radio) return fields["radio:" + radio[1]] ? { value: fields["radio:" + radio[1]] } : null;
      const id = sel.replace(/^#/, "");
      return id in fields ? fields[id] : null;
    },
    querySelectorAll() { return []; },
  };
}
const val = (value, extra) => Object.assign({ value, disabled: false }, extra || {});

test("species as big buttons with icons; a fixed species is a hidden field", () => {
  const html = F.formHtml({ prefix: "an", T, Tiles });
  assert.match(html, /name="an-especie" value="perro"/);
  assert.match(html, /name="an-especie" value="gato"/);
  assert.match(html, /dog-sf-regular\.svg/);
  assert.match(html, /cat-sf-regular\.svg/);
  assert.doesNotMatch(html, /<select[^>]*id="an-especie"/, "no dropdown for the species");
  const fija = F.formHtml({ prefix: "wz-an", T, Tiles, especie: "gato" });
  assert.match(fija, /<input type="hidden" id="wz-an-especie" value="gato">/);
  assert.doesNotMatch(fija, /name="wz-an-especie"/);
});

test("weight on one line in kg, breed optional, height at the withers with its picture, sizes", () => {
  const html = F.formHtml({ prefix: "an", T, Tiles });
  assert.match(html, /Raza \(si la sabés\)/);
  assert.match(html, /id="an-peso"/);
  assert.match(html, />kg</);
  assert.match(html, /id="an-peso-unknown"/);
  assert.match(html, /<div class="af-height" id="an-alto" hidden>/, "the height waits for «No sé» on the weight");
  assert.match(html, /src="\/static\/animals\/altura-cruz\.webp"/);
  assert.match(html, /Altura hasta la cruz/);
  assert.match(html, /id="an-tamanos" hidden/);
  for (const t of ["chico", "mediano", "grande"]) assert.match(html, new RegExp('name="an-tamano" value="' + t + '"'));
  assert.doesNotMatch(html, /<fieldset/, "no frame");
  assert.match(F.CSS, /\.af-name\{width:16em\}/, "inputs sized by their content");
});

test("an animal with a height and no weight opens with the height in view", () => {
  const html = F.formHtml({ prefix: "an", T, Tiles, animal: { especie: "perro", nombre: "Toby", altura_cm: 45, peso_kg: null } });
  assert.match(html, /<div class="af-height" id="an-alto">/);
  assert.match(html, /name="an-especie" value="perro" checked/);
});

test("read() gives what the server takes; no species is a sentence, not a default", () => {
  assert.deepEqual(F.read(host({}), "an", T), { error: "Elegí si es perro, gato u otro animal" });
  const base = { "an-nombre": val("Toby"), "an-raza": val(""), "an-edad": val("8"), "an-edad-unidad": val("meses"), "radio:an-especie": "perro", "radio:an-sexo": "macho" };
  const conPeso = F.read(host(Object.assign({}, base, { "an-peso": val("12,5"), "an-peso-unknown": { checked: false }, "an-altura": val("50") })), "an", T);
  assert.deepEqual(conPeso, { especie: "perro", nombre: "Toby", raza: "", sexo: "macho", edad_anios: "", edad_meses: "8", peso_kg: "12,5", altura_cm: "50" },
    "a weight given: the height its hidden field still holds goes too, so editing never wipes a saved one");
  const conAltura = F.read(host(Object.assign({}, base, { "an-peso": val("", { disabled: true }), "an-peso-unknown": { checked: true },
    "an-altura": val("52"), "an-altura-unknown": { checked: false } })), "an", T);
  assert.equal(conAltura.peso_kg, "");
  assert.equal(conAltura.altura_cm, "52");
  const conTamano = F.read(host(Object.assign({}, base, { "radio:an-especie": "gato", "an-peso-unknown": { checked: true },
    "an-altura": val("", { disabled: true }), "an-altura-unknown": { checked: true }, "radio:an-tamano": "grande" })), "an", T);
  assert.equal(conTamano.altura_cm, String(F.SIZES.gato.grande), "a size becomes the height of that size");
  for (const e of ["perro", "gato", "otro"]) {
    const s = F.SIZES[e];
    assert.ok(s.chico < s.mediano && s.mediano < s.grande && s.grande <= 120, e + ": sizes in order, within what the server takes");
  }
});

test("both screens use the shared form, no second copy of the fields", () => {
  const animals = read("../static/platform/account-animals.mjs");
  const wizard = read("../app/modules/turnos/service.mjs");
  assert.match(animals, /Form\.formHtml\(\{ prefix: "an"/);
  assert.match(animals, /Form\.read\(host, "an", T\)/);
  assert.match(wizard, /F\.read\(slot, "wz-an", T\)/);
  for (const s of [animals, wizard]) assert.doesNotMatch(s, /id="(an|wz-an)-altura"|id="(an|wz-an)-peso"/, "fields live in animal-form.mjs only");
  const fp = read("../app/core/static_fingerprint.py");
  assert.match(fp, /"platform\/animal-form\.mjs"/);
  assert.match(fp, /"platform\/choice-tiles\.mjs"/);
});

test("the same cancelled request repeated shows once", () => {
  const src = read("../static/platform/account-requests.mjs");
  const start = src.indexOf("function sinRepetidas(");
  let depth = 0, end = -1;
  for (let i = src.indexOf("{", start); i < src.length; i++) {
    if (src[i] === "{") depth++;
    else if (src[i] === "}" && --depth === 0) { end = i + 1; break; }
  }
  const sinRepetidas = new Function(src.slice(start, end) + "; return sinRepetidas;")();
  const c = { estado: "cancelada", servicio_id: "cp", centro_slug: "z", animal_nombre: "Toby", turno_dt: "2026-12-01T09:00", cancelada_por: "paciente" };
  const otra = Object.assign({}, c, { turno_dt: "2026-12-02T09:00" });
  const aprob = { estado: "aprobada", servicio_id: "cp", turno_dt: "2026-12-01T09:00" };
  const out = sinRepetidas([c, Object.assign({}, c), Object.assign({}, c), Object.assign({}, c), otra, aprob, Object.assign({}, aprob)]);
  assert.equal(out.length, 4, "four identical cancelled rows are one; another date and other states stay");
  assert.equal(out.filter((x) => x.estado === "aprobada").length, 2, "only cancelled rows collapse");
});
