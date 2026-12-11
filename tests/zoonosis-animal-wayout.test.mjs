/* zoonosis-animal-wayout.test.mjs — booking for an animal (Zoonosis): the step offers only what fits.

   A neutered animal is never offered for castration and an animal of another species never for a
   one-species service — not as a row, not as a sentence (nobody needs that explained, Ivan 2026-11-28);
   the new-animal form asks nothing the service already settles; a server refusal (a direct POST, a
   list gone stale) is one short sentence and «Elegir otro animal». The species comes from the catalog
   field `especie`, never from the service's name; the center is never «el hospital».

   Source contract on service.mjs (the wizard is not a loadable module, same style as
   service-success-donate.test.mjs) plus the real link parser of account-animals.mjs.

   Run:  node --test tests/zoonosis-animal-wayout.test.mjs   (from the root) */
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as AnimalForm from "../static/platform/animal-form.mjs";
import * as Tiles from "../static/platform/choice-tiles.mjs";
import { receiptHtml } from "./lineage/appointment-card.mjs";

const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");
const src = read("../app/modules/turnos/service.mjs") + "\n" + read("../app/modules/turnos/service-logic.mjs");
const animals = read("../static/platform/account-animals.mjs");
const json = (rel) => JSON.parse(read(rel));

function body(source, name) {
  const start = source.indexOf("function " + name + "(");
  assert.ok(start > -1, name + " exists");
  let depth = 0;
  for (let i = source.indexOf("{", start); i < source.length; i++) {
    if (source[i] === "{") depth++;
    else if (source[i] === "}" && --depth === 0) return source.slice(start, i + 1);
  }
  throw new Error("unbalanced " + name);
}

test("the species of the service comes from the catalog field and nothing else", () => {
  const fn = body(read("../app/modules/turnos/service-logic.mjs"), "especieDelServicio");
  assert.match(fn, /servicio\.especie/);
  assert.doesNotMatch(fn, /nombre|name|slug|\.id\b|indexOf|test\(/, "never guessed from the service's name or id");
  const especie = new Function("servicio", fn + "; return especieDelServicio(servicio);");
  assert.equal(especie({ especie: "Gato", nombre: "Castración de perros" }), "gato");
  assert.equal(especie({ especie: "perro" }), "perro");
  assert.equal(especie({ nombre: "Castración de gatos" }), "", "a name alone says nothing");
  assert.equal(especie({ especie: "conejo" }), "");
});

test("the example pack says the species of each neutering service", () => {
  const servicios = json("../packs/example-town/servicios.json");
  const lista = Array.isArray(servicios) ? servicios : servicios.servicios || Object.values(servicios);
  const castra = lista.filter((s) => s && s.castracion);
  assert.ok(castra.length >= 2);
  for (const s of castra) assert.match(String(s.especie), /^(perro|gato)$/, s.id);
});

test("the new-animal form is the shared one, without a frame, and the step comes back under the header", () => {
  const form = body(src, "animalFormHtml");
  assert.match(form, /'<div class="wz-an-form" id="wz-an-form">' \+\s+F\.formHtml\(\{ prefix: "wz-an"/);
  assert.doesNotMatch(form, /wz-center-picker|fieldset/, "no box around the form");
  assert.doesNotMatch(body(src, "mountAnimal"), /<fieldset/, "the step itself has no frame");
  const mostrar = body(src, "mostrarPasoAnimal");
  assert.match(mostrar, /getElementById\("stznav"\)/, "measured against the site's sticky header");
  const calls = [];
  const run = (nav, titulo, caja, alto) => {
    calls.length = 0;
    new Function("document", "window", "TITLE_EL", mostrar + "; return mostrarPasoAnimal;")(
      { getElementById: () => ({ getBoundingClientRect: () => ({ bottom: nav }) }) },
      { innerHeight: alto, pageYOffset: 1000, scrollTo: (x, y) => calls.push(y) },
      { getBoundingClientRect: () => ({ top: titulo }) })({ getBoundingClientRect: () => caja });
    return calls.slice();
  };
  assert.deepEqual(run(72, -40, { top: 20, bottom: 400 }, 900), [1000 - 40 - 88], "the title went under the header: back below it");
  assert.deepEqual(run(72, 120, { top: 180, bottom: 600 }, 900), [], "all in view: nothing moves");
  assert.deepEqual(run(72, -900, { top: -100, bottom: 1500 }, 900), [1000 - 100 - 88], "a box taller than the screen: its own start");
});

test("«Mis animales» says who ticked a castration it will not let the person untick", () => {
  const T = (_k, _v, fallback) => fallback;
  const check = new Function("T", body(animals, "neuteredBoxText") + body(animals, "neuteredCheckHtml") + "; return neuteredCheckHtml;")(T);
  assert.match(check({ sexo: "hembra" }), />Ya está castrada<\/span>/, "a female: «castrada» in the box too");
  assert.match(check({ sexo: "macho" }), />Ya está castrado<\/span>/);
  const delCentro = check({ castrado: true, castrado_en: "2026-11-06" });
  assert.match(delCentro, / checked disabled aria-describedby="an-castrado-note"/);
  assert.match(delCentro, /<p class="an-check-note" id="an-castrado-note">Lo marcó el centro<\/p>$/);
  const declarado = check({ castrado: true, castrado_en: null });
  assert.match(declarado, /id="an-castrado" checked>/);
  assert.doesNotMatch(declarado, /disabled|Lo marcó/);
  assert.doesNotMatch(check({ castrado: false }), /checked|disabled|Lo marcó/);
  const texto = new Function("T", body(animals, "neuteredText") + "; return neuteredText;")(T);
  assert.equal(texto({ sexo: "hembra" }), "castrada");
  assert.equal(texto({ sexo: "macho" }), "castrado");
  assert.equal(texto({}), "castrado");
  assert.match(animals, /#an-host>\.dcard\+\.dcard\{margin-top:16px\}/, "the animals' cards do not touch");
});

test("the step offers only animals of the service's species, never a neutered one for castration", () => {
  const paso = new Function(body(src, "animalesDelPaso") + "; return animalesDelPaso;")();
  const mishi = { id: 1, especie: "gato", nombre: "Mishi", castrado: true };
  const toby = { id: 2, especie: "perro", nombre: "Toby", castrado: false };
  const nina = { id: 3, especie: "gato", nombre: "Nina", castrado: false, servicios_abiertos: ["cg"] };
  const luna = { id: 4, especie: "gato", nombre: "Luna", castrado: false };
  assert.deepEqual(paso([mishi, toby, nina, luna], "cg", true, "gato"), [luna], "no dog, no neutered cat, no cat with an open booking");
  assert.deepEqual(paso([mishi, toby], "cp", true, "perro"), [toby]);
  assert.deepEqual(paso([mishi], "cg", true, "gato"), [], "nothing fits: the form alone");
  assert.deepEqual(paso([mishi, toby], "v", false, "gato"), [mishi], "a neutered cat is fine for a visit");
  assert.deepEqual(paso([mishi, toby], "x", false, ""), [mishi, toby], "a catalog without the species filters nothing");
  assert.deepEqual(paso(null, "x", true, "gato"), []);
});

test("what is not offered is not explained: no sentence about the animals left out", () => {
  const fn = body(src, "mountAnimal");
  assert.match(fn, /var candidatos = animalesDelPaso\(animales, servicio\.id, esCastracion\(\), especieDelServicio\(\)\);/);
  assert.doesNotMatch(src, /yaCastradosHtml|nombresJuntos|zooContacto|animalHref|wz-an-note|wz-an-outs/);
  assert.doesNotMatch(src, /service\.animal\.(neutered|other_species|fix_link|whatsapp|call|names_and)/);
  // a new animal saved from the form is the one the booking is for, whatever was offered before
  assert.match(fn, /wiz\.animalId = nuevo\.id;\s+wiz\.respuestas = \{\};\s+wiz\.animalNuevo = false;\s+mountAnimal\(todos\);/);
  const start = src.indexOf("function abrirForm(");
  assert.doesNotMatch(src.slice(start, src.indexOf("fetch(", start)), /wz-an-nuevo/, "«Cambiar» exists only once an animal is chosen");
});

test("a saved animal and «Agregar otro animal» are equal big buttons; the form opens only after it", () => {
  const fn = body(src, "mountAnimal");
  assert.match(fn, /var formAbierto = !elegido && \(wiz\.animalNuevo \|\| !candidatos\.length\);/);
  assert.match(fn, /if \(formAbierto\) abrirForm\(!!wiz\.animalNuevo\);/);
  assert.match(fn, /id="wz-an-agregar"/);
  assert.match(fn, /wiz\.animalNuevo = true; mountAnimal\(animales\);/);
  const pick = fn.match(/class="wz-cta-sec wz-an-pick"/g) || [];
  assert.ok(pick.length >= 1, "a saved animal is a big button");
  assert.match(fn, /class="wz-cta-sec wz-an-pick" id="wz-an-agregar"/, "the same button for a new one");
  assert.doesNotMatch(src, /service\.animal\.(or_new|add_other|saved)\b/, "no «O agregá otro animal:» line");
});

test("the new-animal form asks nothing the service already settles", () => {
  const form = (servicio) => new Function("servicio", "esc", "T", "F", "Tiles",
    body(src, "esCastracion") + body(src, "especieDelServicio") + body(src, "animalFormHtml") + "; return animalFormHtml(F, Tiles);")(
    servicio, (s) => String(s), (_k, _v, fallback) => fallback, AnimalForm, Tiles);
  const gato = form({ especie: "gato", castracion: true });
  assert.match(gato, /<input type="hidden" id="wz-an-especie" value="gato">/);
  assert.doesNotMatch(gato, /name="wz-an-especie"|¿Qué animal es\?/, "a cat service asks no species");
  assert.doesNotMatch(gato, /wz-an-castrado|Ya está castrado/, "castration asks no «ya está castrado»");
  const visita = form({});
  assert.match(visita, /name="wz-an-especie" value="perro"/, "species as big buttons");
  assert.match(visita, /dog-sf-regular\.svg/);
  assert.match(visita, /cat-sf-regular\.svg/);
  assert.match(visita, /id="wz-an-castrado"/, "elsewhere the box stays");
});

test("a server refusal for the animal is its one sentence and «Elegir otro animal», back in the same step", () => {
  const m = src.match(/res\.j\.error === "animal_ya_castrado" \|\| res\.j\.error === "animal_otra_especie"\)\) \{([\s\S]*?)return;\s*\}/);
  assert.ok(m, "its own branch");
  assert.match(m[1], /esc\(res\.j\.detalle\) \+ ' <button type="button" class="wz-change-link" id="wz-an-otro">' \+\s*esc\(salida\.texto\)/);
  assert.match(m[1], /fetchAnimales\(\)\.then/, "the step reads the animals again, the refused one is gone from it");
  assert.match(src, /salida\.url === "\/service\/" \+ encodeURIComponent\(servicio\.id\) &&/, "only when the action leads back to this service");
  assert.match(src, /res\.j\.error === "animal_requerido" \|\| res\.j\.error === "animal_otra_especie"/,
    "an animal of another species is a refusal with its next step, not a generic error");
  assert.doesNotMatch(src, /accion2|otraHtml/, "one way out, never two");
});

test("the summary names the animal after a reload too", () => {
  // the wizard no longer holds the chosen animal: the saved request names it
  const html = receiptHtml({ successResp: { id: 7, estado: "pendiente", animal_nombre: "Firulais" } },
    { centroAnimales: () => true });
  assert.match(html, /<div class="wz-success-lab">Animal<\/div><div class="wz-success-val">Firulais<\/div>/);
});

test("the panel's shared service form and account screen do not call every center «el hospital»", () => {
  // The Zoonosis desk edits its services and its own account on the same screens as the hospital's.
  const content = read("../static/platform/admin-content.mjs");
  const cartel = new Function(body(content, "cartelTemplate") + "; return cartelTemplate;")();
  for (const modo of ["walkin", "walkin_con_orden", "solicitud", "solicitud_con_orden"]) {
    assert.doesNotMatch(cartel(modo, "Lunes a viernes de 8 a 12", "Zoonosis Sur"), /hospital/i, modo);
    assert.doesNotMatch(cartel(modo, "", ""), /hospital/i, modo);
  }
  assert.match(cartel("solicitud_con_orden", "", "Zoonosis Sur"), /mesa de admisión del Zoonosis Sur\.$/);
  assert.match(content, /knob_approval_label", null, "Lo confirma el centro"\)/);
  for (const lang of ["es", "en"]) {
    assert.doesNotMatch(json("../locales/" + lang + "/admin.content.json")["admin.content.catalog.services.knob_approval_label"], /hospital/i);
    assert.doesNotMatch(json("../locales/" + lang + "/admin.system.json")["admin.system.account.security.shared_hint"], /hospital/i);
  }
});

test("no text on the animal path sends the person to «el hospital»", () => {
  for (const lang of ["es", "en"]) {
    const service = json("../locales/" + lang + "/service.json");
    const booking = json("../locales/" + lang + "/booking.json");
    const modulo = json("../app/modules/turnos/locales/" + lang + "/booking.json");
    const mail = json("../locales/" + lang + "/mail.json");
    const textos = Object.entries(service).filter(([k]) => k.startsWith("service.animal.") || k === "service.submit.blocked_absences")
      .concat(Object.entries(booking).filter(([k]) => k.startsWith("booking.error.animal_")))
      .concat(Object.entries(modulo).filter(([k]) => k.includes("no_show_blocked")))
      .concat([["mail.animal", mail["mail.animal"]]]);
    assert.ok(textos.length > 8, lang);
    for (const [k, v] of textos) assert.doesNotMatch(String(v), /hospital/i, lang + " " + k);
  }
});
