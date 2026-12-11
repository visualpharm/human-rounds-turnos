// tests/admin-doctor-screens-diet.test.mjs — the doctor's screens say only what
// carries information (2026-11-15).
//
// Mis turnos and Mis pacientes drew a dash in every cell with nothing to say,
// the phone row of Mis turnos captioned the DNI and spelled the age on a line
// of its own, and a doctor's request search offered to find a doctor.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const read = (rel) => fs.readFileSync(new URL("../" + rel, import.meta.url), "utf8");
const css = read("static/root/admin-direct.css").replace(/\/\*[\s\S]*?\*\//g, " ");

test("Mis turnos: a cell with nothing to say is blank and the age rides next to the name on the phone", () => {
  const src = read("static/platform/admin-my-appointments.mjs");
  assert.match(src, /var sinDato = vacia\(html\);\s+if \(sinDato\) html = "";/);
  assert.match(src, /if \(c\.key === "paciente" && conEdad\) \{/);
  assert.match(src, /<span class="mt-edad-junto" data-export-omit>, ' \+ edad \+ "<\/span>"/);
  assert.ok(!src.includes("data-unit"), "the age no longer carries a unit attribute");
  // Hidden in the wide table (the age has its own column there), shown in the phone row.
  assert.ok(css.includes(".mt-edad-junto{display:none;}"));
  assert.ok(css.includes("#sec-mis-turnos .cnt-table td[data-col='edad']{display:none;}"));
  assert.ok(css.includes("#sec-mis-turnos .cnt-table .mt-edad-junto{display:inline;font-weight:400;}"));
  // Only the room keeps a caption: a DNI and a triage colour read by themselves.
  assert.ok(css.includes("#sec-mis-turnos .cnt-table td[data-col='consultorio']::before{content:attr(data-label) \" \";}"));
  assert.ok(!css.includes("#sec-mis-turnos .cnt-table td[data-col='dni']::before"));
});

test("Mis turnos on a phone: the first contact glyph stands on the name's edge, as in Mis pacientes", () => {
  // Admin review 2026-11-22: when the icons opened their own line on 390, the
  // first glyph stood 14px right of the name (centred in its 44px tap box).
  const two = css.indexOf("@media(max-width:1100px){\n    #sec-mis-turnos");
  assert.ok(two >= 0, "the two-line row block");
  const block = css.slice(two, css.indexOf("@media(max-width:640px){\n    #sec-usuarios", two));
  assert.ok(block.includes("#sec-mis-turnos .cnt-table td[data-col='contacto']>.cnt-ico-link:first-child{margin-left:-6px;}"));
  assert.match(block, /@media\(max-width:640px\),\(pointer:coarse\)\{\s*#sec-mis-turnos \.cnt-table td\[data-col='contacto'\]>\.cnt-ico-link:first-child\{margin-left:-12px;\}\s*\}/);
  // The tap box keeps its size (format.mjs): only its place moves.
  assert.ok(!block.includes(".cnt-ico-link{width"));
});

test("Mis pacientes: no dash for an unset field, and the phone card names its two dates", () => {
  const src = read("static/platform/admin-doctor-patients.mjs");
  assert.ok(!src.includes(">—<"), "no dash placeholder is rendered");
  assert.ok(!src.includes("dp-sin-entrevista"));
  // 2026-11-30: the panel's one phone card hides an empty cell and draws a «label»
  // cell as two columns (16.11: label and value, never one run-on phrase).
  assert.match(src, /key: "turno",[^\n]*card: "label" \}/);
  assert.match(src, /key: "entrevista",[^\n]*card: "label" \}/);
  const css = read("static/root/admin-direct.css");
  assert.ok(css.includes("table.cnt-table.tbl-cards td[data-col]:empty,"));
  assert.ok(css.includes("table.cnt-table.tbl-cards td[data-card=label]{flex:0 0 100%;display:flow-root;padding-left:132px;}"));
  assert.ok(css.includes("table.cnt-table.tbl-cards td[data-card=label]::before{content:attr(data-label);float:left;width:124px;margin-left:-132px;"));
});

test("Mis pacientes on a phone: the row starts on the title's edge, the age closes the name's line", () => {
  // 2026-11-29: no triage in a catalogue of people. The patient cell is the first DOM cell,
  // so the card's first text sits on the title's edge (admin-left-edge.spec.mjs); the age
  // rides next to the name where its own column is not drawn, and the export does not
  // repeat it in the Paciente column.
  const src = read("static/platform/admin-doctor-patients.mjs");
  assert.ok(!src.includes("queue-triage") && !src.includes("dp-triage") && !src.includes('key: "triage"'),
    "no triage chip, column or class is left");
  assert.ok(src.includes('<span class="dp-edad-junto" data-export-omit>'));
  assert.ok(src.includes(".dp-edad-junto{display:none;}"));
  assert.ok(src.includes("#sec-mis-pacientes .dp-hide-edad .dp-edad-junto{display:inline;}"));
  assert.match(src, /key: "edad",[^\n]*card: "hide" \}/);
  assert.ok(src.includes("#sec-mis-pacientes .cnt-table .dp-edad-junto{display:inline;}"));
  // The contact icons' line: the first glyph, not its tap box, stands on the card's edge, and
  // the cell does not clip the box that steps back (the card's cells are overflow:visible;
  // geometry: admin-left-edge.spec.mjs).
  assert.ok(src.includes("#sec-mis-pacientes .cnt-table td[data-col='contacto']>.cnt-ico-link:first-child{margin-left:-6px;}"));
  // Same media as the 44px tap box itself (format.mjs), inside the list's card block.
  assert.ok(src.includes("@container tbl-card (min-width:0){#sec-mis-pacientes .cnt-table .dp-edad-junto{display:inline;}"));
  assert.ok(src.includes("@media(max-width:640px),(pointer:coarse){#sec-mis-pacientes .cnt-table td[data-col='contacto']>.cnt-ico-link:first-child{margin-left:-12px;}}"));
});

test("Solicitudes: a doctor searches by patient or DNI, the desk by patient or doctor", () => {
  // A doctor sees only its own requests, so «o médico» would find nothing there.
  // The doctor picker and the service/centre columns stay as they are: hiding the
  // picker could send an approval to a colleague's agenda unseen (review 15.11).
  const html = read("templates/admin/solicitudes.html");
  assert.ok(html.includes("{% set sol_search = t('admin.queue.filters.buscar_placeholder_medico', 'Paciente o DNI') if rol == 'medico' else "));
  assert.ok(html.includes("search={'id': 'q', 'placeholder': sol_search}"));
  assert.ok(!read("static/root/admin-app.js").includes("med-propio"));
});

test("Onboarding: the cards keep a 16px edge and the days are said once", () => {
  const html = read("templates/admin/doctor-workspace.html");
  assert.ok(html.includes("{% if onboarding %} dw-workspace--setup{% else %} dw-workspace--agendas{% endif %}"));
  assert.ok(!html.includes("dw-days-readonly"));
  const dw = read("static/platform/doctor-workspace.css");
  assert.ok(dw.includes(".dw-workspace--setup{padding:16px;box-sizing:border-box}"));
  // The finish row adds nothing to that edge: «Guardar y empezar» sits 16px above the bottom.
  assert.ok(dw.includes(".dw-workspace--setup>[data-finish-section]{padding:0}"));
});
