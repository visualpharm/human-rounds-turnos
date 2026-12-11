// Usability round 28, J20. «Cambiar día u hora» opens on the turno's own doctor; in «Otras fechas» the
// days that doctor does not attend looked as alive as any other and did not answer, and nothing said the
// other professionals attend other days. The grid is the booking wizard's own (one component), so both
// read the same: a day with no time is plainly off, and «Cualquiera» says how many more days it opens.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { css, gridHtml } from "../static/platform/calendar-grid.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const fill = (s, vars) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));
const T = (_k, vars, s) => fill(s, vars);
const Tn = (_k, n, vars, one, other) => fill(n === 1 ? one : other, Object.assign({ n }, vars));
const esc = (s) => String(s);

function selector(search) {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function quienLink(medicoId, texto)", "// «Jueves 3, 08:00»");
  return new Function("window", "servicio", "esc", "T", "Tn", body + "\nreturn quienesHtml;")(
    { location: { search } }, { id: "clinica" }, esc, T, Tn);
}

const ANA = { id: "ana", nombre: "Ana Uno", horas: ["2031-03-06T08:00", "2031-03-06T08:20", "2031-03-13T08:00"] };
const BETO = { id: "beto", nombre: "Beto Dos", horas: ["2031-03-06T09:00", "2031-03-07T09:00", "2031-03-10T09:00"] };
const CARO = { id: "caro", nombre: "Caro Tres", horas: ["2031-03-07T10:00", "2031-03-11T10:00"] };

test("«Cualquiera» says how many more days it opens than the marked doctor", () => {
  const html = selector("?slots=1&change=9&medico=ana")([ANA, BETO, CARO], "ana");
  // the 7th, the 10th and the 11th: days someone else attends and Ana does not
  assert.ok(html.includes('href="/service/clinica/book?slots=1&change=9&medico=">Cualquiera (3 días más)</a>'), html);
  // it is the selector's own line: no second paragraph
  assert.equal((html.match(/<p /g) || []).length, 1, html);
});

test("the count is over each person's days of the whole window, not the first days' times", () => {
  // `horas` are the times of a person's first days; `dias` every day of the window they attend
  const ana = { id: "ana", nombre: "Ana Uno", horas: ["2031-03-06T08:00"], dias: ["2031-03-06", "2031-03-13", "2031-03-20"] };
  const beto = { id: "beto", nombre: "Beto Dos", horas: ["2031-03-06T09:00", "2031-03-07T09:00"],
    dias: ["2031-03-06", "2031-03-07", "2031-03-10", "2031-03-11", "2031-03-12", "2031-03-13", "2031-03-14"] };
  const html = selector("?slots=1&change=9&medico=ana")([ana, beto], "ana");
  assert.ok(html.includes(">Cualquiera (5 días más)</a>"), html);
});

test("one more day reads in the singular", () => {
  const html = selector("?slots=1&medico=ana")([ANA, { id: "beto", nombre: "Beto Dos", horas: ["2031-03-06T09:00", "2031-03-07T09:00"] }], "ana");
  assert.ok(html.includes(">Cualquiera (1 día más)</a>"), html);
});

test("no more days, or nobody marked: plain «Cualquiera»", () => {
  const mismos = selector("?slots=1&medico=beto")([{ id: "ana", nombre: "Ana Uno", horas: ["2031-03-06T08:00"] }, BETO], "beto");
  assert.ok(mismos.includes(">Cualquiera</a>"), mismos);
  const nadie = selector("?slots=1")([ANA, BETO], "");
  assert.ok(nadie.includes('<strong aria-current="true">Cualquiera</strong>'), nadie);
  // people sent without their hours (an older answer): nothing is claimed
  const sinHoras = selector("?slots=1&medico=a")([{ id: "a", nombre: "A" }, { id: "b", nombre: "B" }], "a");
  assert.ok(sinHoras.includes(">Cualquiera</a>"), sinHoras);
});

test("the phrase is in the Spanish and English catalogs, with its singular", () => {
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(read("locales/" + lang + "/service.json"));
    for (const key of ["service.slots.pick_any_more", "service.slots.pick_any_more_one"]) {
      assert.ok(cat[key] && cat[key].includes("{n}"), lang + " " + key);
    }
  }
});

test("a day with no time is off in the grid, and reads off", () => {
  const html = gridHtml([{ dia: "2031-03-06", className: "medcal-libre" }],
    { dateAttr: "data-slot-date", disableMissing: true, today: "2031-03-04", fromToday: true, trimLeading: true });
  assert.match(html, /data-slot-date="2031-03-07" disabled>/);
  assert.match(html, /class="medcal-dia medcal-libre" data-slot-date="2031-03-06">/);
  // off days do not borrow a theme's body grey (#656e67 in the municipal theme read as an ordinary day):
  // their ink is a fixed share of the text colour in every theme, and they are not bold
  const rule = (css.match(/\.medcal-dia:disabled\{([^}]*)\}/) || [])[1] || "";
  assert.match(rule, /color:color-mix\(in srgb,var\(--text\) 38%,transparent\)/, rule);
  assert.match(rule, /font-weight:400/, rule);
  assert.doesNotMatch(rule, /var\(--text-4\)/, rule);
});

test("the change screen and the booking wizard draw the same grid and the same selector", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.equal((service.match(/Cal\.gridHtml\(/g) || []).length, 1);
  assert.match(service, /disableMissing: true/);
  assert.match(service, /: quienesHtml\(d\.profesionales, PREFERRED_MEDICO\)\)/);
});
