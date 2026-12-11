// Agent usability study 2026-11-28, round 3. Each fix the judge ordered is
// pinned here by what the patient reads.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as L from "../static/platform/listing.mjs";
import { receiptHtml } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const json = (p) => JSON.parse(read(p));
const service = read("app/modules/turnos/service.mjs") + "\n" + read("app/modules/turnos/service-logic.mjs");

function fn(src, name) {
  const start = src.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " exists");
  const indent = src.slice(src.lastIndexOf("\n", start) + 1, start);
  const end = src.indexOf("\n" + indent + "}", start);
  return src.slice(start, end);
}

test("J33: a turno that confirms itself never says the center assigns the professional", () => {
  // Confirmá: no «lo asigna el centro» line for a service that confirms itself.
  assert.match(service, /var confirmaAlEnviar = !!\(servicio\.auto_confirmar \|\| servicio\.apertura_mismo_dia\);/);
  assert.match(service, /!wiz\.slotMedico && !confirmaAlEnviar && !centroAnimales\(\)\)/);
  // The receipt names the doctor the server put onto the turno; an approved
  // turno without one says nothing of who attends.
  const receipt = fn(service, "successSummaryHtml");
  // (round 22: through the one function Confirmá reads too)
  assert.match(receipt, /var atiende = profesionalDelTurno\(respuesta\);/);
  assert.match(fn(read("app/modules/turnos/service-logic.mjs"), "profesionalDelTurno"), /wiz\.slotMedico \|\| r\.medico_asignado \|\|/);
  assert.match(receipt, /assignedByCenter: conHora && !aprobada && !atiende && !centroAnimales\(\)/);
  const sent = { slotDia: "2031-03-04", slotHora: "09:00" };
  const aprobada = receiptHtml({ ...sent, successResp: { id: 7, estado: "aprobada" } });
  assert.doesNotMatch(aprobada, /lo asigna el centro/);
  assert.match(receiptHtml({ ...sent, successResp: { id: 7, estado: "aprobada", medico_asignado: "Dr. Dos" } }),
    /<div class="pt-medico">Dr\. Dos<\/div>/);
  // An approved turno names only the server's doctor, never the one the
  // time was picked with (round 22, J6).
  const otro = receiptHtml({ ...sent, slotMedico: "Dra. Una", slotMedicoId: "m1",
    successResp: { id: 7, estado: "aprobada", medico_asignado: "Dr. Dos" } });
  assert.match(otro, /<div class="pt-medico">Dr\. Dos<\/div>/);
  assert.doesNotMatch(otro, /Dra\. Una/);
  // Confirmed by the server with no time picked here (a reload, a same-day
  // opening): the card says the response's date, never «El centro confirma la fecha».
  const sinHora = receiptHtml({ successResp: { id: 8, estado: "aprobada", turno_dt: "2031-03-05T10:30:00-03:00" } });
  assert.match(sinHora, /req-st-upcoming/);
  assert.match(sinHora, /<div class="pt-cuando">[^<]*2031[^<]*<\/div>/);
  assert.doesNotMatch(sinHora, /confirma la fecha|id="turno-/);
  const create = read("app/modules/turnos/booking_create.py");
  // One helper names the doctor on the first answer, its repeat and a lost race.
  assert.equal(create.split("    _name_assigned_doctor(out, ").length - 1, 3);
  assert.match(read("app/modules/turnos/api_models.py"), /medico_asignado: str \| None = None/);
});

test("J34: the receipt of a service booked without an order says what to do with a referral", () => {
  const receipt = fn(service, "successSummaryHtml");
  assert.match(receipt, /servicio\.modo === "solicitud" && !centroAnimales\(\)\) \{/);
  for (const lang of ["es", "en"]) {
    const cat = json("locales/" + lang + "/service.json");
    assert.ok(cat["service.success.row_order"], lang);
    assert.ok(cat["service.success.no_order"], lang);
  }
});

test("J36, J37: the litter question has «No sé» and an unanswered question is marked where it is", () => {
  const py = read("app/modules/turnos/animal_questions.py");
  assert.match(py, /"id": "cria"[^}]*"No sé"\]/s);
  const mark = fn(service, "marcarPreguntaFaltante");
  assert.match(mark, /wz-an-q-falta/);
  assert.match(mark, /scrollIntoView/);
  assert.match(service, /marcarPreguntaFaltante\(falta, T\("service\.animal\.pick_option"/);
  for (const lang of ["es", "en"]) {
    assert.ok(json("locales/" + lang + "/service.json")["service.animal.pick_option"], lang);
  }
});

test("J41: doctors found by a search keep their specialty though every row has the same one", () => {
  const cols = [{ t: "link", key: "medico", avatar: true },
                { t: "link", key: "especialidad", href: "esp_href", sub: true }];
  const row = (n) => ({ medico: "Doc " + n, especialidad: "Odontología", esp_href: "/d/odontologia" });
  const rows = [row(1), row(2)];
  assert.deepEqual(Object.keys(L.colapso(cols, rows, rows).skip), ["1"]);
  assert.deepEqual(Object.keys(L.colapso(cols, rows, rows, false, true).skip), []);
  const home = read("templates/index.html");
  assert.match(home, /cols: MED_COLS, rows: mds,\s*options: \{[^}]*keepContext: true/);});

test("round 25 J9: services found by a search keep their centre though every row is at the same one", () => {
  // «Vacunatorio» and «Trabajo Social», both at one CAPS: the column folded
  // and a service that exists at three centres did not say which one it was.
  const cols = [{ t: "link", key: "nombre" },
                { t: "link", key: "centro", href: "centro_href", sub: true }];
  const row = (n) => ({ nombre: n, centro: "CAPS Ostende", centro_href: "/center/caps-ostende" });
  const rows = [row("Vacunatorio"), row("Trabajo Social")];
  assert.deepEqual(Object.keys(L.colapso(cols, rows, rows).skip), ["1"]);
  assert.deepEqual(Object.keys(L.colapso(cols, rows, rows, false, true).skip), []);
  // every list drawn as the result of a search keeps it, whoever draws it
  assert.ok(read("static/platform/listing.mjs")
    .includes("var KEEP_CONTEXT = opts.keepContext === true || opts.searchResults === true;"));
});

test("J42: the minors-only lede names the service and reads in dark text", () => {
  assert.match(service, /T\("service\.who\.pediatric_lede", \{ servicio: servicioNombre\(\) \}/);
  for (const lang of ["es", "en"]) {
    assert.ok(json("locales/" + lang + "/service.json")["service.who.pediatric_lede"].includes("{servicio}"), lang);
  }
  assert.match(read("static/platform/dependents.mjs"), /\.dep-lede\{[^}]*color:var\(--text\)/);
});

test("J43: a grandchild and a nephew can be added as dependents, on the site and at the desk", () => {
  assert.match(read("app/cuentas/accounts.py"), /DEPENDENT_RELATIONSHIPS = \([^)]*"nieto", "sobrino"/);
  assert.match(read("app/admin_panel/admin_patients.py"), /_RELATIONSHIPS = [^\n]*"nieto", "sobrino"/);
  for (const f of ["static/platform/dependents.mjs", "static/platform/admin-patients.mjs"]) {
    assert.match(read(f), /"nieto", "sobrino"/, f);
  }
  for (const lang of ["es", "en"]) {
    const mine = json("locales/" + lang + "/account.mine.json");
    const desk = json("locales/" + lang + "/admin.queue.json");
    assert.ok(mine["account.mine.dependents.rel_grandchild"] && mine["account.mine.dependents.rel_nephew"], lang);
    assert.ok(desk["admin.queue.dependents.relation.grandchild"] && desk["admin.queue.dependents.relation.nephew"], lang);
  }
});
