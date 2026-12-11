// Agent usability study 2026-11-28, round 10. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import "./helpers/service-logic-global.mjs";
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));

// J2: on Confirmá the limit's main button names the turno it moves.
test("the limit's button names the day of the turno it moves", () => {
  const service = read("app/modules/turnos/service.mjs");
  const pared = between(service, "function paredDe(it)", "function limiteAvisoHtml(");
  const texto = between(service, "function textoCambioDelLimite(info)", "function mostrarLimite(dest)");
  const Dates = {
    paredInstalacion: (s) => ({ dia: s.slice(0, 10), hora: s.slice(11, 16) }),
    cortaFija: (d) => (d === "2026-11-30" ? "lun 30 nov" : ""),
  };
  const fn = new Function("Dates", "T", pared + texto + "\nreturn textoCambioDelLimite;")(Dates, T);
  assert.equal(fn({ abiertas: [{ turno_dt: "2026-11-30T08:00:00-03:00" }] }), "Cambiar tu turno del lun 30 nov");
  assert.equal(fn({ abiertas: [{ id: 1 }] }), "Cambiar día u hora");
  assert.equal(fn({ abiertas: [{ turno_dt: "2026-11-30T08:00" }, { turno_dt: "2026-12-01T08:00" }] }), "Cambiar día u hora");
  // the held turno replaces the refused time as the main card
  const mostrar = between(service, "function mostrarLimite(dest)", "function perdido(");
  assert.ok(mostrar.includes("bloqueado.parentNode.replaceChild(p, bloqueado);"));
  assert.ok(read("locales/es/service.json").includes('"service.slots.limit_change_held"'));
});

// J8: a time from the unnamed grid of a one-person service is that person's.
test("the unnamed grid of a one-person service names the person", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function nombrarUnico()", "function olvidarSlot()");
  const make = (UNICO, wiz) => new Function("UNICO", "wiz", body + "\nnombrarUnico(); return wiz;")(UNICO, wiz);
  const fl = { id: "fl", nombre: "Facundo Ledesma" };
  const w = make(fl, { slotDia: "2026-12-01", slotHora: "09:00" });
  assert.equal(w.slotMedico, "Facundo Ledesma");
  assert.equal(w.slotMedicoId, "fl");
  assert.equal(make(fl, { slotDia: "2026-12-01", slotHora: "09:00", slotMedico: "Ana" }).slotMedico, "Ana");
  assert.equal(make(null, { slotDia: "2026-12-01", slotHora: "09:00" }).slotMedico, undefined);
  // each grid answer resets it, so a grid that names nobody no longer names the person
  assert.ok(service.includes("if (d && d.medicos) UNICO = d.profesional_unico && d.profesional_unico.id ? d.profesional_unico : null;"));
  // the time picked again after coming back is still recognised as the one named after the person
  assert.ok(service.includes("(!medico && UNICO && wantMedico === UNICO.nombre)"));
});

// J5: with results drawn, the citizen cards and the guides under them are hidden.
test("the home hides the citizen cards under search results", () => {
  const home = read("templates/index.html");
  assert.ok(home.includes(".home-res .citizen,.home-res .info-links"));
  assert.ok(home.includes('if (!guiado) document.documentElement.classList.add("home-res");'));
  assert.equal((home.match(/classList\.remove\("home-q", "home-res"\)/g) || []).length, 3);
});

// J6 + J7: the doctor is named once; the order's fasting line sits under the hours.
test("the request card names the doctor once and keeps the fasting lines in order", () => {
  const src = read("static/platform/appointment-card.mjs");
  assert.ok(src.includes("if (cab && pref.toLowerCase().indexOf(cab.toLowerCase()) === 0) pref = pref.slice(cab.length).trim();"));
  const ayuno = between(src, "var horas = ay.nota", "P.antes(e).forEach");
  const wins = ayuno.indexOf("order_fasting_wins");
  assert.ok(ayuno.indexOf("pasos.push(horas ? ay.nota : ay.texto);") < wins);
  assert.ok(wins < ayuno.indexOf("if (!horas && ay.nota) pasos.push(ay.nota);"));
});

// J4: a person in care can be corrected, not only removed.
test("a person in care has «Corregir datos» that replaces them", () => {
  const src = read("static/platform/dependents.mjs");
  assert.ok(src.includes('class="dep-remove dep-edit"'));
  assert.ok(src.includes("paint(true, items[+a.dataset.i])"));
  assert.ok(src.includes("if (edit && edit.dni) body.dni_anterior = dni(edit.dni);"));
  assert.ok(src.includes("if(edit)items=items.filter(function(x){return x.dni!==edit.dni&&x.dni!==p.dni;});"));
  const prefill = between(src, "function prefill(host, p)", "function wireForm(");
  const els = {};
  const el = (k) => (els[k] = els[k] || { value: "", dataset: {}, checked: false });
  const $ = (sel) => el(sel);
  const dni = (s) => String(s || "").replace(/\D/g, "");
  new Function("$", "dni", prefill + "\nreturn prefill;")($, dni)(null,
    { dni: "50123465", nombre: "Mateo", apellido: "Gómez", nacimiento: "2019-03-12", sexo: "m", vinculo: "hijo" });
  assert.equal(els["#dep-dni"].value, "50123465");
  assert.equal(els["#dep-nac"].value, "12/03/2019");
  assert.equal(els["#dep-nac"].dataset.iso, "2019-03-12");
  assert.equal(els['input[name="dep-sexo"][value="M"]'].checked, true);
  assert.equal(els['input[name="dep-vinculo"][value="hijo"]'].checked, true);
  for (const lang of ["es", "en"]) {
    const j = JSON.parse(read("locales/" + lang + "/account.mine.json"));
    const flat = JSON.stringify(j);
    for (const k of ["edit", "edit_submit", "err_dni_taken"]) assert.ok(flat.includes('"account.mine.dependents.' + k + '"'), lang + " " + k);
  }
});
