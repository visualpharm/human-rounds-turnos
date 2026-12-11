// Agent usability study 2026-11-28, round 9. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as P from "../static/platform/prep.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));
const esc = (s) => String(s);

// J123: with nobody chosen, «Cualquiera» is the marked choice from the first render.
test("the grid of everyone marks «Cualquiera»", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function quienLink(medicoId, texto)", "// «Jueves 3, 08:00»");
  const quienes = new Function("window", "servicio", "esc", "T", body + "\nreturn quienesHtml;")(
    { location: { search: "?slots=1" } }, { id: "trauma" }, esc, T);
  const html = quienes([{ id: "a", nombre: "Ana Pérez" }, { id: "b", nombre: "Beto Gómez" }], "");
  assert.ok(html.includes('<strong aria-current="true">Cualquiera</strong>'), html);
  assert.ok(html.includes('href="/service/trauma/book?slots=1&medico=a"'), html);
  assert.equal((html.match(/aria-current/g) || []).length, 1);
});

// J118: a time from the shared block that a named block also has is that person's;
// the turno card offers the choice of who attends instead of «lo asigna el centro».
test("a shared minute that a person also has is that person's", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function slotEnAgenda(d, want)", "var slotSaltado");
  // a new booking: every block of the grid («Cambiar día» of a held turno: service-change-day)
  const slot = new Function("conocerFotos", "slotGuardado", "bloquesDelCambio", body + "\nreturn slotEnAgenda;")(
    () => {}, (d, h) => d + " " + h, d => d.medicos.slice());
  const t = [{ dia: "2026-12-01", hora: "08:00" }];
  const r = slot({ medicos: [{ medico: "", turnos: t }, { medico: "Ana Pérez", medico_id: "a", turnos: t }] },
    "2026-12-01T08:00");
  assert.equal(r.medico, "Ana Pérez");
  assert.equal(r.medico_id, "a");
  assert.equal(slot({ medicos: [{ medico: "", turnos: t }] }, "2026-12-01T08:00").medico, "");
  // round 20 (J3): the choice lists only the people who hold the chosen time
  assert.ok(service.includes('quienesHtml(conHoraDe, "")'));
});

// J120: on Confirmá a send the limit refuses is not offered — the main button moves the held turno.
test("the limit turns Confirmá's main button into the move", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function cambioDelLimite(info)", "function mostrarLimite(dest)");
  const cambio = new Function("servicio", body + "\nreturn cambioDelLimite;")({ id: "trauma" });
  assert.equal(cambio({ abiertas: [{ id: 7, turno_dt: "2026-12-01T08:00:00-03:00" }] }),
    "/service/trauma/book?slots=1&change=7");
  assert.equal(cambio({ abiertas: [{ id: 7, turno_dt: "x", hsi_imported: true }] }), "");
  assert.equal(cambio({ abiertas: [{ id: 7, turno_dt: "x", turno_pasado: true }] }), "");
  assert.equal(cambio({ abiertas: [{ id: 7 }] }), "");
  assert.equal(cambio({ abiertas: [{ id: 7, turno_dt: "x" }, { id: 8, turno_dt: "y" }] }), "");
  const mostrar = between(service, "function mostrarLimite(dest)", "function perdido(");
  assert.ok(mostrar.includes('a.id = "wz-limit-cta";'));
  assert.ok(mostrar.includes("envio.parentNode.replaceChild(a, envio);"));
  assert.ok(service.includes("if (cambio && cambio !== enBoton)"));
});

// J121: a holder with no birth date on a children's service is never the patient by
// default. Review of round 26: nor is the one child in her care — the wizard asks.
test("a holder of unknown age on a children's service is asked who the visit is for", () => {
  const dep = read("static/platform/dependents.mjs");
  const src = between(dep, "function age(iso, now)", "// Icons8 SF Regular") +
    between(dep, "function esPediatrico(servicio)", "/* --- pantalla completa");
  const plan = new Function(src + "\nreturn plan;")();
  const now = new Date(2026, 10, 28);
  const ped = { edad: { max: 14 } };
  const nene = { nombre: "Tomi", nacimiento: "2020-03-01" };
  const nena = { nombre: "Lola", nacimiento: "2022-05-01" };
  const titular = { nombre: "Andrés" };
  assert.deepEqual(plan([nene], ped, titular, now), { paciente: null, paso: "elegir" });
  assert.deepEqual(plan([nene, nena], ped, titular, now), { paciente: null, paso: "elegir" });
  // with nobody in her care the question still opens: herself, or someone to add
  assert.deepEqual(plan([], ped, titular, now), { paciente: null, paso: "elegir" });
  // a holder of a known age the service does not attend: her one child goes ahead
  assert.deepEqual(plan([nene], ped, { nombre: "Andrés", nacimiento: "1980-01-01" }, now), { paciente: nene, paso: null });
  // a service for adults keeps the holder
  assert.deepEqual(plan([nene], { edad: { min: 18 } }, titular, now), { paciente: titular, paso: null });
  const service = read("app/modules/turnos/service.mjs");
  assert.ok(service.includes("SD.plan(deps, servicio, usuario)"));
});

// J122: the order's fasting line sits right under the fasting hours, once.
test("the order's fasting line follows the fasting hours", () => {
  const e = { id: "lab", nombre: "Análisis", ayuno: { required: true, horas: 8 }, traer: ["DNI"] };
  const html = P.cuerpoHtml(e, '<p class="gana">x</p>');
  assert.ok(html.indexOf('class="prep-key"') < html.indexOf('class="gana"'), html);
  assert.ok(html.indexOf('class="gana"') < html.indexOf('class="prep-cols"'), html);
  assert.equal(P.cuerpoHtml(e), P.cuerpoHtml(e, ""));
  assert.ok(!P.cuerpoHtml({ id: "x", nombre: "X", traer: ["DNI"] }, '<p class="gana">x</p>').includes("gana"));
  const up = read("app/modules/turnos/upload-order.mjs");
  assert.ok(up.includes("function estudioCardHtml(e, mostrarNombre, trasAyuno)"));
});

// A doctor's name is searched as a person — no Latin variants, tier 2.
test("a person's name searches as a person", () => {
  const search = read("static/platform/search.mjs");
  assert.ok(search.includes("if (campos.persona && /^[a-z0-9]+$/.test(vs[i])) continue;"));
  assert.ok(search.includes("if (c && c.persona && tier !== 9) tier = 2;"));
  const home = read("templates/index.html");
  assert.ok(home.includes("v.c = { n: n, tier: tier, persona: persona,"));
});

// J124: back from a result, the home draws the last results of that query at once.
test("the home keeps the results it drew for a query", () => {
  const home = read("templates/index.html");
  assert.ok(home.includes('var SNAP_KEY = "home-res:"'));
  assert.ok(home.includes('window.addEventListener("pagehide"'));
  assert.ok(home.includes('!res.querySelector(".lst-table")'));
  assert.ok(home.indexOf("var SNAP_KEY") > home.indexOf("homeQuery.value = initialQ"));
});
