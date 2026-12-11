/* usability-round38-order.test.mjs — usability round 38, J11 (c6, demo).

   The «Subí tu orden» step's «No la tengo» page opened on «Para hacerte la
   dermatología, primero un médico de Medicina General tiene que darte la
   orden de derivación». The sentence glued a feminine article to the
   lower-cased service name, as if every service were a study a patient has
   done: «hacerte la dermatología», «hacerte la cardiología», «hacerte la
   resonancia». Rule: one whole phrase per language with the service's name
   as the catalog writes it, «Para pedir un turno de {service}, …»; a page
   without a name says «Para pedir este turno, …».

   This cuts stepNoOrden() from service.mjs, runs it with the real es/en
   catalogs, and reads the line under the title for every service of the
   demo pack that asks for an order.

   Run:  node --test tests/usability-round38-order.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SERVICE = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
const leer = (p) => JSON.parse(readFileSync(new URL("../" + p, import.meta.url), "utf8"));
const CAT = { es: leer("locales/es/service.json"), en: leer("locales/en/service.json") };
const PACK = leer("packs/example-town/servicios.json").servicios;

function cut(name) {
  const start = SERVICE.indexOf("function " + name + "(");
  assert.ok(start > 0, name);
  const end = SERVICE.indexOf("\n    }\n", start);
  return SERVICE.slice(start, end + 6);
}

function sub(lang, nombre) {
  const ctx = {
    slotPrevio: false, servicio: { nombre }, data: {}, centro: { slug: "sampleton-hospital" },
    host: { innerHTML: "" }, sub: null,
    T(k, vars, f) {
      let s = k in CAT[lang] ? CAT[lang][k] : f;
      Object.keys(vars || {}).forEach((v) => { s = s.split("{" + v + "}").join(vars[v]); });
      return s;
    },
    esc: (s) => String(s),
    setStep() {}, widenHost() {}, setTitle() {}, setSteps() {}, olvidarSlot() {}, holdLiberar() {}, stepOrden() {},
    setSub(s) { ctx.sub = s; },
    $: () => ({ addEventListener() {} }),
  };
  vm.runInNewContext(cut("stepNoOrden") + "\nstepNoOrden();", ctx);
  return ctx.sub;
}

test("J11: Dermatología reads «Para pedir un turno de Dermatología»", () => {
  assert.match(sub("es", "Dermatología"), /^Para pedir un turno de Dermatología, primero /);
  assert.match(sub("en", "Dermatology"), /^To book a Dermatology appointment, /);
});

test("J11: every service of the demo that asks for an order reads with the same phrase", () => {
  const conOrden = PACK.filter((s) => /_con_orden$/.test(String(s.modo || "")) || s.orden === true);
  assert.ok(conOrden.length >= 3, String(conOrden.length));
  for (const s of conOrden) {
    const linea = sub("es", s.nombre);
    assert.ok(linea.startsWith("Para pedir un turno de " + s.nombre + ", "), linea);
    assert.doesNotMatch(linea, /hacerte|\bla la\b/, linea);
  }
});

test("J11: a page without the service's name still reads whole", () => {
  assert.match(sub("es", ""), /^Para pedir este turno, primero /);
  assert.match(sub("en", ""), /^To book this appointment, /);
});
