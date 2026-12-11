// Agent usability study 2026-11-29, round 12. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";
import * as B from "../static/platform/search.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));

// J32: a service's name opens its page; booking stays on the time button.
test("a search row's name opens the service page, the time books", () => {
  const s = { id: "eco", nombre: "Ecografía", centro: "hp", modo: "solicitud" };
  const row = B.servRow(s, {});
  assert.equal(row.href, "/service/eco");
  assert.equal(row.turno_href, "/service/eco/book");
  // with an order already uploaded the name keeps the wizard, order included
  const conOrden = B.servRow(s, {}, { extraQuery: "order=tok" });
  assert.equal(conOrden.href, "/service/eco/book?order=tok");
  assert.equal(conOrden.turno_href, "/service/eco/book?order=tok");
  // a walk-in service has no booking at all
  assert.equal(B.servRow({ ...s, modo: "demanda" }, {}).turno_href, "");
});

// J33: a guide that says «no fasting» in its own words shows in Mis turnos too.
test("the request card shows a no-fasting note as Confirmá does", () => {
  const Prep = {
    ayuno: (e) => ({ hay: false, nota: e.nota || "" }),
    antes: () => [],
    traer: () => [],
  };
  // The box of the real card (static/platform/appointment-card.mjs).
  const run = (it) => prepBox(Prep, it);
  const nota = "El ecocardiograma transtorácico habitual no necesita ayuno.";
  assert.ok(run({ preparacion: [{ nota }] }).includes(nota));
  assert.equal(run({ preparacion: [{}] }), "");
});

// J31: with no free time the button asks for an extra appointment, resting
// in the off look until the case has words; a failed chat send says retry.
test("the no-slots step asks for an extra appointment and waits for the case", () => {
  const service = read("app/modules/turnos/service.mjs");
  // the click goes on to the next step, the request leaves on Confirmá
  assert.ok(service.includes('T("service.noslots.continue_extra", null, "Seguir con el sobreturno →")'));
  const listo = between(service, "function pintarListo()", "caso.addEventListener(\"input\"");
  assert.ok(listo.includes('nextBtn.setAttribute("aria-disabled", "true")'));
  assert.ok(listo.includes('nextBtn.removeAttribute("aria-disabled")'));
  assert.ok(service.includes("wiz.casoChatLog.push({ role: \"user\", texto: texto });\n        alCambiar();"));
  for (const lang of ["es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"]) {
    const cat = JSON.parse(read("locales/" + lang + "/service.json"));
    assert.ok(cat["service.noslots.continue_extra"], lang + " continue_extra");
    assert.equal(cat["service.noslots.request_extra"], undefined, lang + " first label gone");
    assert.ok(cat["service.noslots.case_chat_retry"], lang + " case_chat_retry");
    assert.equal(cat["service.noslots.case_chat_error"], undefined, lang + " old key gone");
  }
});

// J34: a change that already carries the new time opens on Confirmá, titled so.
test("a change with its time goes straight to confirm", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.ok(service.includes('var avanzandoSolo = !!slotParam() && (MODE === "turno" || ELEGIR_PRIMERO || !!ordenPrecargada || !!CAMBIO);'));
  const page = read("app/patient_web/site_page_service.py");
  assert.ok(page.includes('"page.wizard.confirm_change"'));
});

// J35: a new query on the home moves the results up under the sticky bar.
test("the home brings fresh results into view", () => {
  const home = read("templates/index.html");
  assert.ok(home.includes("function subirAResultados(q)"));
  assert.match(home, /renderResultados\(q\.value\);\s*subirAResultados\(q\.value\);/);
});

// J36: the receipt's «Mis turnos» lands on the new turno's card.
test("the receipt links to the new turno's card and the list opens it", () => {
  const service = read("app/modules/turnos/service.mjs");
  const fn = between(service, "function misTurnosHref(id)", "function slotParam()");
  const href = new Function(fn + "\nreturn misTurnosHref;")();
  assert.equal(href(42), "/my-requests?turno=42");
  assert.equal(href("x"), "/my-requests");
  assert.equal(href(undefined), "/my-requests");
  assert.ok(service.includes("misTurnosHref((wiz.successResp || {}).id)"));
  assert.ok(service.includes("misTurnosHref(completedId)"));

  const router = read("app/patient_web/patient_site_router.py");
  assert.ok(router.includes('"/account?turno=" + turno + "#turnos"'));

  const src = read("static/platform/account-requests.mjs");
  const enlace = between(src, "function turnoDelEnlace(lista)", "function irAlTurno(it)");
  const pick = (search, orden) => new Function("window", "esPasado", enlace + "\nreturn turnoDelEnlace;")(
    { location: { search } }, (it) => !!it.pasado)(orden);
  const orden = [{ id: 7 }, { id: 42 }, { id: 9, pasado: true }];
  assert.equal(pick("?turno=42", orden), orden[1]);
  assert.equal(pick("?x=1&turno=42", orden), orden[1]);
  assert.equal(pick("?turno=420", orden), null);
  assert.equal(pick("?turno=9", orden), null, "a past one is not the new one");
  assert.equal(pick("", orden), null);
  // only that card's preparation is open
  assert.ok(src.includes("expanded: it === abierto"));
  assert.ok(src.includes("var abierto = nuevo || proximo;"));
  // the card carries the anchor the receipt's link names
  assert.match(card({ dates: null }).cardHtml({ id: 42, estado: "pendiente" }, { idx: 0 }), /^<section [^>]* id="turno-42">/);
});

// J37: the promise of what we write is body size in dark ink.
test("Confirmá's notice line reads in dark ink", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.ok(service.includes('".wz-sec-p{font-size:var(--fs-body);line-height:1.5;color:var(--text);margin:6px 0 0;}"'));
});

// J28: a center's search with nothing found says so in its words.
test("a center's empty search has its own line in every language", () => {
  for (const lang of ["es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"]) {
    const cat = JSON.parse(read("locales/" + lang + "/listing.json"));
    assert.ok(cat["listing.center_empty"], lang);
  }
});
