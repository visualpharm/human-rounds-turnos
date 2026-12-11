/* usability-round46-no-order.test.mjs — usability round 46, J4 (demo, c6).

   «No tengo la orden» of Ginecología y Obstetricia (Con orden) said only
   «Sacar turno con Medicina General», though Control prenatal at the same
   Maternity Center serves the same need and asks for no order. Rule: when the
   page's data names that service (`sin_orden`, site_page_service
   .no_order_sibling), the screen offers it first — one line and its own
   button — and Medicina General stays below it; without it, the screen is as
   before. The server side is tests/test_usability_round46_no_order.py.

   Cuts stepNoOrden() from service.mjs and runs it with the real catalogs.

   Run:  node --test tests/usability-round46-no-order.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SERVICE = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
const leer = (p) => JSON.parse(readFileSync(new URL("../" + p, import.meta.url), "utf8"));
const CAT = { es: leer("locales/es/service.json"), en: leer("locales/en/service.json") };

function cut(name) {
  const start = SERVICE.indexOf("function " + name + "(");
  assert.ok(start > 0, name);
  const end = SERVICE.indexOf("\n    }\n", start);
  return SERVICE.slice(start, end + 6);
}

function pantalla(lang, data) {
  const ctx = {
    slotPrevio: false, servicio: { nombre: "Ginecología y Obstetricia" }, data, centro: { slug: "maternity-center" },
    host: { innerHTML: "" },
    T(k, vars, f) {
      let s = k in CAT[lang] ? CAT[lang][k] : f;
      Object.keys(vars || {}).forEach((v) => { s = s.split("{" + v + "}").join(vars[v]); });
      return s;
    },
    esc: (s) => String(s),
    setStep() {}, widenHost() {}, setTitle() {}, setSteps() {}, olvidarSlot() {}, holdLiberar() {}, stepOrden() {},
    setSub() {},
    $: () => ({ addEventListener() {} }),
  };
  vm.runInNewContext(cut("stepNoOrden") + "\nstepNoOrden();", ctx);
  return ctx.host.innerHTML;
}

const SIB = { nombre: "Control prenatal", href: "/service/control-prenatal-maternity/book" };

test("J4: the no-order service of the same need comes first, Medicina General stays", () => {
  const html = pantalla("es", { clinico_href: "/d/clinica", sin_orden: SIB });
  const sib = html.indexOf('href="/service/control-prenatal-maternity/book"');
  const gen = html.indexOf('href="/d/clinica"');
  assert.ok(sib !== -1, html);
  assert.ok(gen !== -1, html);
  assert.ok(sib < gen, html);
  assert.match(html, /Control prenatal/);
  assert.match(html, /Sacar turno con Medicina General/);
  // the sibling is the main button; Medicina General the second one
  assert.match(html, /class="wz-cta-lg" href="\/service\/control-prenatal-maternity\/book"/);
  assert.doesNotMatch(html, /class="wz-cta-lg" href="\/d\/clinica"/);
});

test("J4: English reads whole", () => {
  const html = pantalla("en", { clinico_href: "/d/clinica", sin_orden: SIB });
  assert.match(html, /Control prenatal/);
  assert.doesNotMatch(html, /mismo centro|Sacar turno de/, html);
});

test("J4: without a sibling the screen is as before", () => {
  const html = pantalla("es", { clinico_href: "/d/clinica" });
  assert.match(html, /class="wz-cta-lg" href="\/d\/clinica"/);
  assert.doesNotMatch(html, /\/service\//);
});
