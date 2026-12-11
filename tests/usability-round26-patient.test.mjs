// Agent usability study 2026-11-28, round 26, J3, and its review: a service
// with an age limit never fills in a person it cannot show to fit. A holder of
// known age outside the range is not the patient and is not listed in «¿Para
// quién es la atención?». A holder whose age is unknown on a children's
// service is listed — nobody can say she does not fit — but never pre-filled:
// the wizard opens on the question, and she answers it.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as SD from "../static/platform/dependents.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const service = read("app/modules/turnos/service.mjs");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));

// The real elegirPaciente of service.mjs, bound to a stub wizard.
const elegirCon = (wiz) => new Function("wiz",
  between(service, "function elegirPaciente(p)", "function pacienteElegido(dep)") + "; return elegirPaciente;")(wiz);

const NOW = new Date(2026, 11, 2);
const ped = { id: "pediatria", nombre: "Pediatría", edad: { max: 14 } };
const adultos = { nombre: "Clínica de adultos", edad: { min: 18 } };
const sinLimite = { nombre: "Vacunación" };
const sinFecha = { dni: "97001004", nombre: "Andrés", apellido: "Prueba" };
const adulto = { dni: "97001004", nombre: "Andrés", apellido: "Prueba", nacimiento: "1985-03-01" };
const benja = { dni: "60000001", nombre: "Benjamín", nacimiento: "2017-05-01", vinculo: "hijo" };
const lola = { dni: "60000002", nombre: "Lola", nacimiento: "2021-08-01", vinculo: "hijo" };
const abuela = { dni: "10000003", nombre: "Rosa", nacimiento: "1950-01-01", vinculo: "madre" };

test("a holder of unknown age is never the pre-filled patient of a children's service: the question opens", () => {
  // the state of the round: a portal account without a birth date, nobody in his care
  assert.deepEqual(SD.plan([], ped, sinFecha, NOW), { paciente: null, paso: "elegir" });
  // one child in his care is not filled in either: it may be for him or for the child
  assert.deepEqual(SD.plan([benja], ped, sinFecha, NOW), { paciente: null, paso: "elegir" });
  assert.deepEqual(SD.plan([benja, lola], ped, sinFecha, NOW), { paciente: null, paso: "elegir" });
  assert.deepEqual(SD.plan([abuela], ped, sinFecha, NOW), { paciente: null, paso: "elegir" });
});

test("a holder of known age outside the range gives way to who fits", () => {
  assert.deepEqual(SD.plan([], ped, adulto, NOW), { paciente: null, paso: "agregar" });
  assert.deepEqual(SD.plan([benja], ped, adulto, NOW), { paciente: benja, paso: null });
  assert.deepEqual(SD.plan([benja, lola], ped, adulto, NOW), { paciente: null, paso: "elegir" });
  assert.deepEqual(SD.plan([benja, abuela], ped, adulto, NOW), { paciente: benja, paso: null });
});

test("a holder the service attends stays the direct way", () => {
  const chica = { dni: "5", nacimiento: "2013-01-01" };
  assert.deepEqual(SD.plan([], ped, chica, NOW), { paciente: chica, paso: null });
  // adults only: the holder, known or not — only a children's service asks
  assert.deepEqual(SD.plan([benja], adultos, adulto, NOW), { paciente: adulto, paso: null });
  assert.deepEqual(SD.plan([benja], adultos, sinFecha, NOW), { paciente: sinFecha, paso: null });
  assert.deepEqual(SD.plan([benja], sinLimite, sinFecha, NOW), { paciente: sinFecha, paso: null });
});

test("the list of people to choose: who fits, and the holder nobody can say does not", () => {
  assert.deepEqual(SD.pacientesAptos(sinFecha, [benja, abuela], ped, NOW), [sinFecha, benja]);
  assert.deepEqual(SD.pacientesAptos(sinFecha, [], ped, NOW), [sinFecha]);
  // a known age outside the range is not listed
  assert.deepEqual(SD.pacientesAptos(adulto, [benja, lola, abuela], ped, NOW), [benja, lola]);
  assert.deepEqual(SD.pacientesAptos(adulto, [], ped, NOW), []);
  assert.deepEqual(SD.pacientesAptos(adulto, [benja, abuela], adultos, NOW), [adulto, abuela]);
  assert.deepEqual(SD.pacientesAptos(sinFecha, [benja], adultos, NOW), [sinFecha]);
  assert.deepEqual(SD.pacientesAptos(sinFecha, [benja, abuela], sinLimite, NOW), [sinFecha, benja, abuela]);
  assert.equal(SD.titularSinEdad(sinFecha, ped, NOW), true);
  assert.equal(SD.titularSinEdad(adulto, ped, NOW), false);
  assert.equal(SD.titularSinEdad(sinFecha, adultos, NOW), false);
});

// The real afterCuenta of service.mjs against a stub wizard.
async function despuesDeLaCuenta({ usuario, deps, servicio, viaAuth = false }) {
  const s = { agregar: null, elegir: null, ofrecer: 0, confirm: 0 };
  const env = {
    centroAnimales: () => false, host: { firstElementChild: null, contains: () => true },
    wiz: { usuario, paciente: null, dependientes: [] }, servicio, depsPrefetch: Promise.resolve(deps),
    fetchDependientes: () => Promise.resolve(deps), loadDependents: () => Promise.resolve(SD),
    stepAgregarPaciente: (fn, lede, salida) => { s.agregar = { fn, lede, salida }; },
    stepElegirPaciente: (d, fn) => { s.elegir = { deps: d, fn }; },
    stepOfrecerHijo: () => { s.ofrecer++; }, pacienteElegido: () => {}, stepConfirm: () => { s.confirm++; },
    T, servicioNombre: () => servicio.nombre, dependentsNoDisponibles: () => { throw new Error("no module"); },
  };
  env.elegirPaciente = elegirCon(env.wiz);
  const names = Object.keys(env);
  const src = between(service, "function afterCuenta(viaAuth)", "function stepEdadAntesDeOrden(");
  // eslint-disable-next-line no-new-func
  const afterCuenta = new Function(...names, src + "; return afterCuenta;")(...names.map((n) => env[n]));
  afterCuenta(viaAuth);
  await new Promise((r) => setTimeout(r, 0));
  return { s, wiz: env.wiz };
}

test("the wizard opens on «¿Para quién es la atención?» for a holder it cannot show to fit", async () => {
  // Andrés of the round: session already open, no birth date, nobody in his care
  const { s, wiz } = await despuesDeLaCuenta({ usuario: sinFecha, deps: [], servicio: ped });
  assert.equal(s.confirm, 0, "never Confirmá with him filled in");
  assert.equal(wiz.paciente, null);
  assert.ok(s.elegir, "the question, with him in it and the way to add a child");
  assert.equal(s.agregar, null, "never a form with no way out");
  // he answers «me»: the turno is his, by his own word
  s.elegir.fn(sinFecha);
  assert.equal(wiz.paciente, sinFecha);
  assert.equal(wiz.titularElegido, true);
  assert.equal(s.confirm, 1);
  // a holder whose age is known and outside the range, nobody to pick: the
  // form to add the child, with the service page as the way out
  const conFecha = await despuesDeLaCuenta({ usuario: adulto, deps: [], servicio: ped });
  assert.equal(conFecha.s.confirm, 0);
  assert.equal(conFecha.s.elegir, null);
  assert.equal(conFecha.s.agregar.lede, "Pediatría atiende a menores: agregalo para pedir el turno.");
  assert.equal(conFecha.s.agregar.salida, true);
});

test("with people in his care the holder of unknown age still answers the question himself", async () => {
  const uno = await despuesDeLaCuenta({ usuario: sinFecha, deps: [benja], servicio: ped });
  assert.equal(uno.wiz.paciente, null, "one child in his care is not filled in for him");
  assert.equal(uno.s.confirm, 0);
  assert.ok(uno.s.elegir);
  uno.s.elegir.fn(benja);
  assert.equal(uno.wiz.paciente, benja);
  assert.ok(!uno.wiz.titularElegido);
  assert.equal(uno.s.confirm, 1);
  // a holder of known age outside the range: the one child that fits is the patient
  const conocido = await despuesDeLaCuenta({ usuario: adulto, deps: [benja], servicio: ped });
  assert.equal(conocido.wiz.paciente, benja);
  assert.equal(conocido.s.confirm, 1);
  // adults only: the holder, with the child in his care never in the way
  const ad = await despuesDeLaCuenta({ usuario: adulto, deps: [benja], servicio: adultos });
  assert.equal(ad.wiz.paciente, adulto);
  assert.equal(ad.s.confirm, 1);
});

test("the question lists the holder with who fits, and every form in it has a way out", () => {
  const paso = between(service, "function stepElegirPaciente(deps, onDone)", "function pacienteElegido(dep)");
  assert.ok(paso.includes("aptos: SD.pacientesAptos(wiz.usuario, deps || [], servicio)"), paso);
  // a portal holder with no name is «Yo», never an empty button
  assert.ok(paso.includes('sinNombre: T("service.patient.myself", null, "Yo")'), paso);
  const elegir = between(read("static/platform/dependents.mjs"), "function renderElegir(host, opts)", "// glyph mint del panel");
  assert.ok(elegir.includes("label(p) || opts.sinNombre"), elegir);
  // the form opened from the list closes back onto the list
  assert.ok(elegir.includes("function () { paint(false); }"));
  // the form that stands alone (nobody to pick) keeps «Cancelar» and names the service page
  const agregar = between(service, "function stepAgregarPaciente(onDone, customLede, salida)", "function stepElegirPaciente(");
  assert.ok(agregar.includes("onCancel: function () { onDone(null); }"), agregar);
  assert.ok(agregar.includes('salida: salida ? { href: "/service/" + encodeURIComponent(servicio.id), texto: servicioNombre() } : null'), agregar);
  const form = between(read("static/platform/dependents.mjs"), "function renderAgregar(host, opts)", "function renderElegir(host, opts)");
  assert.ok(form.includes('<p class="dep-salida"><a class="stz-link" href="'), form);
});

test("«Volver a solicitar» is the same booking page, so the same default", () => {
  const card = read("static/platform/appointment-card.mjs");
  assert.ok(card.includes("data-again href=\"/service/' + encodeURIComponent(it.servicio_id) + '/book\">"));
});

// The order-first way in: the real startOrdenConEdad.
async function ordenConEdad({ usuario, deps, servicio, sinModulo = false }) {
  const s = { orden: 0, gate: 0, elegir: null, cargas: 0, roto: 0 };
  const edad = await import("../static/platform/age.mjs");
  const env = {
    servicio, Edad: edad, host: { firstElementChild: null, contains: () => true },
    wiz: { usuario: null, paciente: null }, fetchSesion: () => Promise.resolve(usuario),
    fetchDependientes: () => Promise.resolve(deps), saveIdent: () => {},
    loadDependents: () => { s.cargas++; return sinModulo ? Promise.reject(new Error("offline")) : Promise.resolve(SD); },
    stepOrden: () => { s.orden++; },
    stepElegirPaciente: (_d, fn) => { s.elegir = fn; }, stepEdadAntesDeOrden: () => { s.gate++; },
    dependentsNoDisponibles: () => { s.roto++; },
  };
  env.elegirPaciente = elegirCon(env.wiz);
  const names = Object.keys(env);
  const src = between(service, "function startOrdenConEdad()", "function stepAgregarPaciente(");
  // eslint-disable-next-line no-new-func
  new Function(...names, src + "; return startOrdenConEdad;")(...names.map((n) => env[n]))();
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  return { s, wiz: env.wiz };
}

test("an unknown age only stops the order step on a children-only service", async () => {
  // not children-only: straight on, with no module to wait for — and none to fail
  const ad = await ordenConEdad({ usuario: sinFecha, deps: [benja], servicio: adultos, sinModulo: true });
  assert.equal(ad.wiz.paciente, sinFecha);
  assert.deepEqual([ad.s.orden, ad.s.cargas, ad.s.roto], [1, 0, 0]);
  const mayores = await ordenConEdad({ usuario: sinFecha, deps: [], servicio: { nombre: "Geriatría", edad: { min: 60, max: 120 } }, sinModulo: true });
  assert.deepEqual([mayores.s.orden, mayores.s.cargas, mayores.s.roto], [1, 0, 0]);
  // the holder a service attends goes straight on too
  const chica = { dni: "5", nacimiento: "2013-01-01" };
  const propia = await ordenConEdad({ usuario: chica, deps: [], servicio: ped, sinModulo: true });
  assert.equal(propia.wiz.paciente, chica);
  assert.deepEqual([propia.s.orden, propia.s.cargas], [1, 0]);
});

test("on a children-only service the order step waits for the answer of a holder of unknown age", async () => {
  const solo = await ordenConEdad({ usuario: sinFecha, deps: [], servicio: ped });
  assert.deepEqual([solo.s.orden, solo.s.gate], [0, 0]);
  assert.ok(solo.s.elegir, "the question, him in it");
  solo.s.elegir(sinFecha);
  assert.equal(solo.wiz.paciente, sinFecha);
  assert.equal(solo.wiz.titularElegido, true);
  assert.equal(solo.s.orden, 1);
  const conHijo = await ordenConEdad({ usuario: sinFecha, deps: [benja], servicio: ped });
  assert.equal(conHijo.s.orden, 0, "not filled in with the one child");
  conHijo.s.elegir(benja);
  assert.equal(conHijo.wiz.paciente, benja);
  assert.equal(conHijo.s.orden, 1);
  // a known age outside the range: who fits, or the gate
  const conocido = await ordenConEdad({ usuario: adulto, deps: [benja], servicio: ped });
  assert.equal(conocido.wiz.paciente, benja);
  assert.equal(conocido.s.orden, 1);
  const nadie = await ordenConEdad({ usuario: adulto, deps: [], servicio: ped });
  assert.deepEqual([nadie.s.orden, nadie.s.gate], [0, 1]);
});

// «Cambiar paciente» on Confirmá: the real pacienteOptions.
function opciones(u, deps, servicio, modulo) {
  const src = between(service, "function pacienteOptions(u, deps)", "/* \"Para\" pasa a poder cambiarse");
  // eslint-disable-next-line no-new-func
  return new Function("Dependents", "servicio", "Edad", src + "; return pacienteOptions;")(modulo, servicio, null)(u, deps);
}

test("«Cambiar paciente» lists who the service attends, and the holder of unknown age", () => {
  assert.deepEqual(opciones(sinFecha, [benja, abuela], ped, SD), [sinFecha, benja]);
  assert.deepEqual(opciones(adulto, [], ped, SD), []);
  assert.deepEqual(opciones(adulto, [benja, abuela], adultos, SD), [adulto, abuela]);
  assert.deepEqual(opciones(adulto, [benja], sinLimite, SD), [adulto, benja]);
  // the picker names the holder by who she is, not by her place in the list
  const picker = between(service, "function paintPicker(picker)", "var otra = ");
  assert.ok(!/i === 0/.test(picker), picker);
  assert.ok(picker.includes("p === u"));
  // picking the holder there is her own word too
  assert.ok(picker.includes("elegirPaciente(opciones[+b.dataset.i]); stepConfirm();"), picker);
  // and it waits for the module that owns the rule whenever the service has an age limit
  assert.ok(between(service, "function wirePacienteChange(u, deps)", "function paintPicker(picker)")
    .includes("if (Dependents || (!(deps || []).length && !conLimiteDeEdad())) { paintPicker(picker); return; }"));
});

test("Confirmá never shows the holder of unknown age as the patient unless she said so", () => {
  const confirm = between(service, "function stepConfirm()", "var ordenFotoSrc");
  assert.ok(confirm.includes("if (titularSinLugar()) { wiz.paciente = null; afterCuenta(false); return; }"), confirm);
  const src = between(service, "function titularSinLugar()", "function stepConfirm()");
  const sinLugar = (wiz, servicio, extra) => new Function("Dependents", "wiz", "servicio", "centroAnimales", "cambio",
    "pacienteDelTurno", src + "; return titularSinLugar();")(SD, wiz, servicio,
    () => !!(extra && extra.animales), extra && extra.cambio, () => wiz.paciente || wiz.usuario || {});
  assert.equal(sinLugar({ usuario: sinFecha, paciente: sinFecha }, ped), true, "filled in by a default");
  assert.equal(sinLugar({ usuario: sinFecha, paciente: null }, ped), true);
  // her own answer stands: Confirmá is drawn, and never sends her round again
  assert.equal(sinLugar({ usuario: sinFecha, paciente: sinFecha, titularElegido: true }, ped), false);
  assert.equal(sinLugar({ usuario: sinFecha, paciente: benja }, ped), false);
  assert.equal(sinLugar({ usuario: adulto, paciente: adulto }, ped), false, "a known age reads the reason instead");
  assert.equal(sinLugar({ usuario: sinFecha, paciente: sinFecha }, adultos), false);
  assert.equal(sinLugar({ usuario: sinFecha, paciente: sinFecha }, ped, { animales: true }), false);
  assert.equal(sinLugar({ usuario: sinFecha, paciente: sinFecha }, ped, { cambio: { id: 7 } }), false);
  // one writer of «who the turno is for» once a person answers
  const elegir = between(service, "function elegirPaciente(p)", "function pacienteElegido(dep)");
  assert.ok(elegir.includes("wiz.titularElegido = p === wiz.usuario;"), elegir);
});

// J9: on a phone the sign-up asked «Nombre» and «Apellido» one under the other;
// they share one row, the pair the «Datos» card already draws (.sc-grid2).
test("sign-up asks first and last name in one row, at every width", () => {
  const form = read("static/platform/account-form.mjs");
  const reg = between(form, "function regHtml(p)", "function otpHtml()");
  assert.match(reg, /'<div class="sc-grid2">' \+\s*field\(T\("account\.form\.field\.first_name"[^\n]*\n\s*field\(T\("account\.form\.field\.last_name"[^\n]*\n\s*"<\/div>" \+/);
  // two equal columns that do not fold under 480px, the inputs filling their column
  assert.ok(form.includes('".sc-steps .sc-grid2{grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:0 12px;}"'));
  assert.ok(form.includes('".sc-steps .sc-grid2 .sc-wide{max-width:none;}"'));
  // the card of a signed-in account keeps the same pair
  const datos = between(form, 'field2(T("account.form.field.dni"', 'field2(T("account.form.field.dob"');
  assert.match(datos, /sc-grid2[\s\S]*first_name[\s\S]*last_name/);
});
