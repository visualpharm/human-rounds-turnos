/* zoonosis-owner-path.test.mjs — the owner's path to an animal's appointment (usability round 6z, 2026-11-27).

   The grid of times never stays an empty skeleton (a deadline and one retry); «Elegí tu animal…» goes away
   once the animal is chosen; a guide is for people or for animals, never both; a puppy's age is told in
   months; «Mis animales» shows the appointment ahead and what to bring; a past appointment's card names
   the animal; the demo strip says that «Zoonosis» opens the panel.

   Source contract on service.mjs and the account modules (not loadable without a browser, same style as
   zoonosis-animal-wayout.test.mjs).

   Run:  node --test tests/zoonosis-owner-path.test.mjs   (from the root) */
import "./helpers/service-logic-global.mjs";
import * as Logic from "../app/modules/turnos/service-logic.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";

const read = (rel) => readFileSync(new URL(rel, import.meta.url), "utf8");
const src = read("../app/modules/turnos/service.mjs");
const animals = read("../static/platform/account-animals.mjs");
const requests = read("../static/platform/account-requests.mjs");
const desk = read("../static/platform/admin-animals.mjs");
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
const fill = (_k, vars, fallback) => fallback.replace(/\{(\w+)\}/g, (_m, k) => vars[k]);
const slots = () => Logic.pedirSlots;
const ok = (doc) => ({ ok: true, status: 200, json: () => Promise.resolve(doc) });

test("a request for the agenda that hangs is cut and asked once more", async () => {
  const pedir = slots();
  const calls = [];
  const aborted = [];
  const doc = await pedir("/api/slots/x", (url, opts) => {
    calls.push(url);
    assert.equal(opts.credentials, "include");
    if (calls.length === 1) {
      opts.signal.addEventListener("abort", () => aborted.push(1));
      return new Promise(() => {});  // never answers
    }
    return Promise.resolve(ok({ medicos: [{ id: "a" }] }));
  }, 20, 5);
  assert.deepEqual(calls, ["/api/slots/x", "/api/slots/x"]);
  assert.deepEqual(aborted, [1], "the hung request is aborted");
  assert.equal(doc.medicos.length, 1);
});

test("a 5xx or a network failure is retried once; a second failure rejects", async () => {
  const pedir = slots();
  let n = 0;
  const doc = await pedir("/u", () => Promise.resolve(++n === 1 ? { ok: false, status: 503 } : ok({ medicos: [] })), 50, 1);
  assert.equal(n, 2);
  assert.deepEqual(doc, { medicos: [] });
  n = 0;
  await assert.rejects(pedir("/u", () => { n++; return Promise.reject(new Error("net")); }, 50, 1));
  assert.equal(n, 2, "one retry, never a loop");
});

test("a 4xx is an answer and is not asked again", async () => {
  const pedir = slots();
  let n = 0;
  const doc = await pedir("/u", () => { n++; return Promise.resolve({ ok: false, status: 404 }); }, 50, 1);
  assert.equal(n, 1);
  assert.deepEqual(doc, {});
});

test("the wizard asks for the agenda with a deadline; its first screen waits for its modules without one", () => {
  assert.match(src, /pedirSlots\(slotsUrl\(\), function \(u, o\) \{ return fetch\(u, o\); \}, 8000, 1200, 30000\)/);
  assert.doesNotMatch(src, /conPlazo\(Promise\.all/);
});

test("an agenda that is only slow arrives on the second, longer request", async () => {
  const pedir = slots();
  let n = 0;
  const doc = await pedir("/u", () => {
    n++;
    return new Promise((done) => setTimeout(() => done(ok({ medicos: [{ id: "a" }] })), 40));
  }, 10, 1, 500);
  assert.equal(n, 2);
  assert.equal(doc.medicos.length, 1);
});

test("«Elegí tu animal…» goes away once the animal is chosen or the question answered", () => {
  const attrs = {};
  const aviso = { style: {}, textContent: "", setAttribute: (k, v) => { attrs[k] = v; }, getAttribute: (k) => attrs[k] || null,
    removeAttribute: (k) => { delete attrs[k]; } };
  const $ = (sel) => (sel === "#wz-msg" ? aviso : null);
  const [avisar, limpiar] = new Function("$", "host", body(src, "avisoAnimal") + body(src, "limpiarAvisoAnimal") +
    "; return [avisoAnimal, limpiarAvisoAnimal];")($, {});
  avisar("Elegí tu animal, o agregalo, para pedir el turno.");
  assert.equal(aviso.style.display, "block");
  assert.match(aviso.textContent, /Elegí tu animal/);
  limpiar();
  assert.equal(aviso.textContent, "");
  assert.equal(aviso.style.display, "none");
  // a message of the send itself (not about the animal) is never wiped
  aviso.textContent = "No pudimos enviar el pedido."; aviso.style.display = "block";
  limpiar();
  assert.equal(aviso.textContent, "No pudimos enviar el pedido.");
  assert.equal(aviso.style.display, "block");
  assert.match(src, /if \(elegido\) limpiarAvisoAnimal\(\);/);
  assert.match(body(src, "mountAnimal"), /input\[type=radio\][\s\S]*?limpiarAvisoAnimal\(\);/);
  for (const key of ["service.animal.required", "service.animal.question_required"]) {
    assert.match(src, new RegExp('avisoAnimal\\(T\\("' + key.replace(/\./g, "\\.") + '"'), key);
  }
});

test("a guide is for people or for animals, never both", () => {
  const prepData = [
    { id: "vacuna", match: ["vacuna", "castracion"] },
    { id: "castracion-animal", animales: true, match: ["castracion"] },
  ];
  const match = (text, animales) => Logic.matchPrep(prepData, text, animales);
  const prepFor = (wiz, servicio, animales) => Logic.prepFor(prepData, wiz, servicio, animales);
  assert.equal(match("Castración de perro", true).id, "castracion-animal");
  assert.equal(match("Castración de perro").id, "vacuna");
  assert.equal(match("Vacuna antirrábica", true), null, "an animal's vaccine never shows a person's preparation");
  // an animal's booking reads no order: what a stray order says is not matched
  const wiz = { ai: { campos: { especialidad: { valor: "Vacuna" } } } };
  assert.equal(prepFor(wiz, { nombre: "Vacuna antirrábica" }, true), null);
  assert.equal(prepFor(wiz, { nombre: "Cardiología" }, false).id, "vacuna");
  // collecting results needs no guide, even when the order the patient uploaded names a study
  assert.equal(prepFor(wiz, { nombre: "Entrega de resultados de vacuna" }, false), null);
  assert.equal(match("Retirar resultados"), null);
  assert.match(src, /prepFor\(wiz, servicio, centroAnimales\(\)\)/);
});

test("the example pack has a guide for the neutering of an animal and none of a person's leaks in", () => {
  const guias = json("../packs/example-town/estudios-preparacion.json").estudios;
  const animal = guias.filter((g) => g.animales);
  assert.ok(animal.length >= 1);
  for (const g of animal) {
    assert.ok((g.traer || []).length, g.id);
    assert.doesNotMatch(JSON.stringify(g), /orden médica|hospital|obra social/i, g.id);
  }
});

test("a puppy's age is told in months, on the account and at the desk", () => {
  const age = new Function("T", body(animals, "ageText") + "; return ageText;")(fill);
  assert.equal(age(0, 8), "8 meses");
  assert.equal(age(0, 1), "1 mes");
  assert.equal(age(3, null), "3 años");
  assert.equal(age(1), "1 año");
  assert.equal(age(0), "menos de 1 año");
  assert.equal(age(null), "");
  const t = (_k, fallback) => fallback;
  const deskAge = new Function("t", body(desk, "age") + "; return age;")(t);
  assert.equal(deskAge({ edad_anios: 0, edad_meses: 8 }), "8 meses");
  assert.equal(deskAge({ edad_anios: 0, edad_meses: 1 }), "1 mes");
  assert.equal(deskAge({ edad_anios: 0 }), "Menos de 1 año", "an animal saved before months existed");
  assert.equal(deskAge({ edad_anios: 4, edad_meses: null }), "4 años");
  assert.equal(deskAge({}), "");
});

test("the age field takes years or months, in the account and in the wizard", () => {
  // One animal form for both (static/platform/animal-form.mjs, 2026-11-28): the number and its unit in one row.
  const form = read("../static/platform/animal-form.mjs");
  assert.match(form, /id="' \+ p \+ '-edad-unidad"/);
  assert.match(form, /'<div class="af-row af-inline">' \+ lab\("edad"/);
  assert.match(form, /\.af-inline\{flex-direction:row/);
  assert.match(form, /edad_anios: enMeses \? "" : v\("edad"\), edad_meses: enMeses \? v\("edad"\) : ""/);
  for (const [source, name] of [[animals, "account"], [src, "wizard"]]) assert.match(source, /AnimalForm\.|animal-form\.mjs/, name + " uses the one form");
  for (const lang of ["es", "en"]) {
    const account = json("../locales/" + lang + "/account.json");
    for (const key of ["age_label", "age_unit", "age_years", "age_months", "booking_at", "booking_asked_at", "booking_asked", "bring"]) {
      assert.ok(account["account.animals." + key], lang + " " + key);
    }
  }
});

const turnosDe = (Card) => new Function("T", "esc", "Dates", "Card",
  body(animals, "manageHref") + body(animals, "turnoTexto") + body(animals, "turnosHtml") + "; return turnosHtml;")(
  fill, (s) => String(s), { delServidor: (iso) => "jue 3 dic, 9:30 [" + iso.slice(0, 10) + "]" }, Card);

test("«Mis animales» shows the appointment ahead as THE appointment card and what to bring", () => {
  const C = card({ esc: String, centers: { zoo: { name: "Zoonosis", address: "Av. Bunge 100" } } });
  const html = turnosDe(C);
  const aprobado = html({ turnos: [{ id: 5, estado: "aprobada", servicio: "castracion-perro", servicio_id: "castracion-perro",
    servicio_nombre: "Castración de perro", centro_slug: "zoo", animal_nombre: "Toby", turno_dt: "2099-12-03T09:30:00-03:00",
    turno: "2099-12-03T09:30:00-03:00", llevar: ["Tu DNI", "Correa"] }] });
  assert.match(aprobado, /<div class="an-turno mt-wrap"><section class="req req-rich req-st-upcoming"/);
  assert.match(aprobado, /Castración de perro/);
  assert.match(aprobado, /Zoonosis/);
  assert.match(aprobado, /Av\. Bunge 100/);
  // the card's heading is the animal: the card does not say it again
  assert.doesNotMatch(aprobado, /Animal: Toby/);
  // changed or cancelled in «Mis turnos», that turn open
  assert.match(aprobado, /<a class="req-btn" data-manage href="\/my-requests\?turno=5">/);
  assert.match(aprobado, /Cambiar o cancelar/);
  assert.doesNotMatch(aprobado, /data-cancel|data-cambiar/);
  assert.match(aprobado, /<p class="an-llevar">Qué llevar: Tu DNI; Correa<\/p>/);
  // «Mis turnos» owns the anchor `id="turno-5"`; both panels stay mounted on /account
  assert.doesNotMatch(aprobado, /id="turno-/);
  // a booking whose public row was not read (no `servicio_id`) keeps its one phrase with its time,
  // never a card without its center or asked-for time
  const sinFila = html({ turnos: [{ id: 8, estado: "aprobada", servicio: "castracion-perro", servicio_nombre: "Castración",
    turno: "2099-12-03T09:30:00-03:00" }] });
  assert.match(sinFila, /<p class="an-turno"><a href="\/my-requests\?turno=8">Turno de Castración: jue 3 dic, 9:30 \[2099-12-03\]<\/a><\/p>/);
  assert.doesNotMatch(sinFila, /undefined|null|req-st-|asigna el centro/);
  const pedido = html({ turnos: [{ id: 6, estado: "pendiente", servicio: "castracion-perro", servicio_nombre: "Castración de perro", turno: null, llevar: [] }] });
  assert.match(pedido, /pedido, falta la confirmación/);
  assert.doesNotMatch(pedido, /undefined|null|an-llevar/);
  // the card's pending state, from the public row
  const pendiente = html({ turnos: [{ id: 9, estado: "pendiente", servicio: "castracion-perro", servicio_id: "castracion-perro",
    servicio_nombre: "Castración de perro", centro_slug: "zoo", animal_nombre: "Toby", turno_pedido: "2099-12-04 10:00", llevar: [] }] });
  assert.match(pendiente, /req-st-pending/);
  assert.doesNotMatch(pendiente, /undefined|null|an-llevar|asigna el centro/);
  assert.equal(html({ turnos: [] }), "");
  assert.equal(html({}), "");
});

test("«Mis animales» without the card module still names each turn, one phrase per case", () => {
  const html = turnosDe(null);
  const aprobado = html({ turnos: [{ id: 5, estado: "aprobada", servicio_nombre: "Castración de perro",
    turno: "2026-12-03T09:30:00-03:00", llevar: ["Tu DNI", "Correa"] }] });
  assert.match(aprobado, /<a href="\/my-requests\?turno=5">Turno de Castración de perro: jue 3 dic, 9:30 \[2026-12-03\]<\/a>/);
  assert.match(aprobado, /Tu DNI/);
  assert.match(aprobado, /Correa/);
  const pedido = html({ turnos: [{ id: 6, estado: "pendiente", servicio_nombre: "Castración de perro", turno: null, llevar: [] }] });
  assert.match(pedido, /pedido, falta la confirmación/);
  assert.doesNotMatch(pedido, /undefined|null/);
  const conHora = html({ turnos: [{ id: 7, estado: "pendiente", servicio_nombre: "Castración", turno: "2026-12-04T10:00:00-03:00" }] });
  assert.match(conHora, /pedido para jue 3 dic, 9:30 \[2026-12-04\], falta la confirmación/);
  // saving the animal keeps the appointments the list already had
  assert.match(animals, /Object\.assign\(\{\}, saved, \{ turnos: a\.turnos \}\)/);
});

test("a past or cancelled appointment's card names the animal too", () => {
  // One card for every state (static/platform/appointment-card.mjs).
  const C = card({ dates: null });
  for (const row of [{ estado: "aprobada", turno_pasado: true, turno_dt: "2021-03-04T09:00:00-03:00" }, { estado: "cancelada" }]) {
    const html = C.cardHtml({ id: 1, servicio_id: "castracion", animal_nombre: "Firulais", ...row }, { idx: 0 });
    assert.match(html, /^<section class="req req-muted /);
    assert.match(html, /<div class="pt-medico">Animal: Firulais<\/div>/);
  }
  assert.match(read("../static/platform/appointment-card.mjs"), /T\("account\.mine\.requests\.animal", \{ nombre: it\.animal_nombre \}/);
});

test("the demo strip says that «Zoonosis» opens the panel", () => {
  assert.equal(json("../locales/es/demo.json")["demo.banner.link_zoonosis"], "Panel Zoonosis");
  assert.match(json("../locales/en/demo.json")["demo.banner.link_zoonosis"], /panel/i);
});

test("a center of animals lists veterinarians, never «médicos»", () => {
  for (const lang of ["es", "en"]) {
    assert.ok(json("../locales/" + lang + "/page.json")["page.doctors.title_animals"], lang);
    assert.ok(json("../locales/" + lang + "/listing.json")["listing.col.veterinario"], lang);
  }
  assert.equal(json("../locales/es/page.json")["page.doctors.title_animals"], "Veterinarios");
});
