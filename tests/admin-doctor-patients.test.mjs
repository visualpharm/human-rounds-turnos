// Guardas de fuente para «Mis pacientes» (/admin/my-patients,
// static/platform/admin-doctor-patients.mjs, 2026-08-01): roster
// longitudinal por médico. Mismo patrón que admin-entrevistas.test.mjs —
// node --test sobre el texto de los archivos, sin navegador — alcanza para
// clavar el cableado más el contrato de triage/orden/links. El controlador
// nativo no bootea solo: su template lo importa y lo monta
// (mountDoctorPatients({root, role}) -> disposer con .ready).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const jsPath = join(ROOT, 'static', 'platform', 'admin-doctor-patients.mjs');
const directTemplatePath = join(ROOT, 'templates', 'admin', 'my-patients.html');

test('admin-doctor-patients.mjs exists and is imported by its direct template', () => {
  assert.ok(existsSync(jsPath), 'static/platform/admin-doctor-patients.mjs debe existir');
  const template = readFileSync(directTemplatePath, 'utf8');
  assert.match(template, /static\('platform\/admin-doctor-patients\.mjs'\)/);
});

// Product owner 05.09, 15.09 C3/R2: «filters without frames, label + chevron; one module
// of filters». The doctor picker is an ordinary .adm-sel drawn by the shared
// select builder in a row of the panel's one Toolbar, so the shared
// admin-direct.css rule draws it; no own size or frame.
test('the doctor picker looks like every other .adm-sel: no own CSS for it', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /Filters\.toolbarHtml\(\{\s*name: "dp-picker",\s*filters: Filters\.select\(\{\s*className: "adm-sel adm-picker",[^]*?attrs: \{ id: "dp-medico" \}/);
  assert.doesNotMatch(js, /queue-controls|adm-band|<select/);
  assert.doesNotMatch(js, /#sec-mis-pacientes \.adm-sel|#dp-medico\{/);
  const css = readFileSync(join(ROOT, 'static', 'root', 'admin-direct.css'), 'utf8');
  assert.match(css, /:is\(\.adm-filter-fields,\.cnt-toolbar-filters,\.queue-controls\) select\.adm-sel\{[^}]*border:1px solid transparent/);
  // It chooses what the screen shows, it is not a filter: on the phone it is
  // never folded behind a «Filtros» toggle, and none is planted for it.
  assert.match(css, /:not\(\.filters-open\) select\.adm-sel:not\(\.adm-picker\)\{display:none;\}/);
  const fit = readFileSync(join(ROOT, 'static', 'platform', 'admin-control-fit.mjs'), 'utf8');
  assert.match(fit, /indexOf\(" adm-picker "\) < 0/);
  assert.match(fit, /!plegables\(row\)\.length\) return;/);
});

test('direct template owns the patient roster container', () => {
  const template = readFileSync(directTemplatePath, 'utf8');
  assert.match(template, /<section id="sec-mis-pacientes" aria-labelledby="adm-h1"><\/section>/);
});

test('patient roster is direct-only and keeps query/history state', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /URLSearchParams\(window\.location\.search\)\.get\(["']doctor["']\)/);
  assert.match(js, /window\.addEventListener\("popstate", onPopstate\)/);
  assert.doesNotMatch(js, /SanaAdminRouter|SanaAdminSections|location\.hash|hashchange/);
});

test('server endpoint is doctor-patients with permitir_medico opt-in', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /\/api\/admin\/doctor-patients/);
  const py = readFileSync(join(ROOT, 'app', 'admin_panel', 'doctor_patients_router.py'), 'utf8');
  // Its `openapi_extra` (the answer's model, api_body.docs, and the marker of a handler that gates by
  // hand, core/deps.py STAFF_GATE_DOCS) is documentation only.
  assert.match(py, /@router\.get\("\/api\/admin\/doctor-patients"[,)]/);
  assert.match(py, /gate\(request, permitir_medico=True\)/);
  assert.doesNotMatch(py, /handler|LegacyHandlerShim/);
});

test('the turnos manifest registers doctor_patients as a GET route', () => {
  // routing.py ya no lista rutas de módulos a mano: el loader las construye
  // desde modules/<id>/module.json (contrato Tier 2).
  const manifest = JSON.parse(
    readFileSync(join(ROOT, 'app', 'modules', 'turnos', 'module.json'), 'utf8'));
  const entry = manifest.routes.find(
    (r) => (r.module || r) === 'app.admin_panel.doctor_patients');
  assert.ok(entry, 'doctor_patients debe estar en las rutas del manifiesto');
  assert.ok(entry.methods.includes('GET'));
});

// Product owner 2026-11-29: the roster follows «Mis turnos» — same columns, same
// order, same attendance signal — and has no triage chip: it lists people.
test('the roster follows the order of Mis turnos and reuses its attendance signal, with no triage', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /\{ key: "paciente"[\s\S]*\{ key: "dni"[\s\S]*\{ key: "edad"[\s\S]*\{ key: "asistencia"[\s\S]*\{ key: "resumen"[\s\S]*key: "turno"[\s\S]*key: "entrevista"[\s\S]*key: "contacto"/);
  assert.doesNotMatch(js, /queue-triage|key: "triage"/);
  // The attendance signal is the shared three-bars piece in a 44 px column,
  // never a dot with words of its own.
  assert.match(js, /platform\/attendance-forecast\.mjs/);
  assert.match(js, /Forecast\.cellHtml\(r, T\)/);
  assert.match(js, /key: "asistencia"[^}]*min: 44, max: 44/);
  // The header names the column by attribute (hidden text would widen it: the
  // engine measures a header's text), and equal bars are never factored out.
  assert.match(js, /key: "asistencia"[^}]*repite: true/);
  assert.match(js, /html: Forecast \? Forecast\.headerHtml\(\) : null,\s*attrs: \{ "aria-label": c\.label, title: c\.label, "data-export": c\.label \}/);
  // The header is the panel's one table head; the filler keeps its hidden cell.
  assert.match(js, /Filters\.headHtml\(activas\.map\(/);
  assert.match(js, /if \(c\.relleno\) return \{ key: c\.key, attrs: \{ "aria-hidden": "true" \} \};/);
  assert.doesNotMatch(js, /<th[\s>]/);
  assert.doesNotMatch(js, /c\.barras\s*\? '<span class="sr-only">/);
  assert.doesNotMatch(js, /attendance-dot/);
  assert.match(js, /var DROP = \["dni", "asistencia", "entrevista", "edad", "turno"\]/);
  assert.match(js, /admin\.queue\.my_appointments\.col_dni/);
});

// The summary is about the person, not about the last interview: one short line
// out of the health profile, and nothing at all when there is no history.
test('the summary line: conditions as they are, an allergy as a phrase, nothing without history', async () => {
  const { lineaDeSalud } = await import('../static/platform/admin-doctor-patients.mjs');
  const alergia = (x) => 'Alergia a ' + x;
  assert.equal(lineaDeSalud({ tipo: 'condiciones', items: ['Asthma', 'Smoker'] }, alergia), 'Asthma, Smoker');
  assert.equal(lineaDeSalud({ tipo: 'antecedentes', items: ['Broke a finger once'] }, alergia), 'Broke a finger once');
  assert.equal(lineaDeSalud({ tipo: 'alergias', items: ['penicillin'] }, alergia), 'Alergia a penicillin');
  assert.equal(lineaDeSalud(null, alergia), '');
  assert.equal(lineaDeSalud({ tipo: 'condiciones', items: [] }, alergia), '');
});

test('a patient with no name is said so in hint ink, never by a DNI standing in the name column', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /class="dp-pac-nombre dp-sin-nombre"/);
  assert.match(js, /\.dp-sin-nombre\{font-weight:400;color:var\(--hint-ink\);\}/);
});

test('awaits the canonical table ESM before creating column widths', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /importStatic\("platform\/admin-table\.mjs"\)/);
  assert.match(js, /return m;[\s\S]*?Table\.crear\(/);
  assert.doesNotMatch(js, /window\.SanaTable/);
});

test('uses canonical Format for contact — never a second phone formatter', () => {
  const js = readFileSync(jsPath, 'utf8');
  // the phone says whose it is, the same way «Mis turnos» does (problems.md №4)
  assert.match(js, /fmt\(\)\.contactoQuienHtml\(p\)/);
  assert.doesNotMatch(js, /function\s+telNacional/, 'no debe redefinir el formateador de teléfono');
});

test('uses canonical Format.nombre for patient names', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /return Format\.nombre\(raw\)/);
  assert.match(js, /importStatic\("platform\/format\.mjs"\)/);
  assert.doesNotMatch(js, /SanaFormat/);
  assert.match(js, /var nombrePaciente = nombre\(p\.nombre/);
  assert.match(js, /label: nombre\(m\.nombre\)/);
});

test('Última entrevista links to the direct consultation view', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /"\/admin\/consult\?interview=" \+ encodeURIComponent\(iv\.id\)/);
});

test('direct screen translates the doctor query to the API query', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /URLSearchParams\(window\.location\.search\)\.get\(["']doctor["']\)/);
  assert.match(js, /"\?medico=" \+ encodeURIComponent\(medicoId\)/);
  assert.match(js, /setDirectDoctorUrl\(id\)/);
  assert.match(js, /STATE\.rol === "medico"/);
  assert.match(js, /history\.replaceState/);
});

test('direct screen waits for DOM and preferences, keeps a labelled fitted picker, and keeps consultation links in the direct shell', () => {
  const js = readFileSync(jsPath, 'utf8');
  const template = readFileSync(directTemplatePath, 'utf8');
  assert.match(js, /importStatic\("platform\/admin-preferences\.mjs"\)/);
  assert.match(js, /Promise\.all\(\[i18nReady, prefsReady, datesReady, formatReady, tableReady, sessionReady, filtersReady, forecastReady\]\)/);
  assert.doesNotMatch(js, /SanaPreferences/);
  // Sin boot implícito: el template importa el módulo nativo y lo monta;
  // bootDirectScreen corre a través del .ready del disposer.
  assert.match(js, /export function mountDoctorPatients/);
  assert.match(js, /dispose\.ready = bootDirectScreen\(\)/);
  assert.match(template, /mod\.mountDoctorPatients\(\{ root: host, role: "\{\{ rol \}\}" \}\)/);
  // The shared select builder names the picker (aria-label).
  assert.match(js, /label: T\("admin\.queue\.doctor_patients\.medico_label", null, "Médico"\),/);
  // The picker carries no own size: the shared .adm-sel rule (C3/R2 test).
  assert.match(template, /static\('platform\/admin-control-fit\.mjs'\)[\s\S]*static\('platform\/admin-doctor-patients\.mjs'\)/);
  assert.match(js, /"\/admin\/consult\?interview=" \+ encodeURIComponent\(iv\.id\)/);
});

test('the direct screen reroutes Back and Forward state through popstate', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /window\.addEventListener\("popstate", onPopstate\)/);
  assert.match(js, /function onPopstate\(\) \{ if \(!disposed\) bootDirectScreen\(\)/);
  assert.doesNotMatch(js, /hashchange|location\.hash/);
});

test('mobile roster reflows each semantic row without a horizontal table scroller', () => {
  // 2026-11-30: the card is the panel's one (`tbl-cards`, admin-direct.css); the
  // list only names each column's place on it, and keeps no stacking rule of its own.
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /<table class="cnt-table tbl-cards">/);
  assert.doesNotMatch(js, /apilado:/);
  assert.doesNotMatch(js, /thead\{display:none/);
  // At 720 px only the gutter comes back (the content wrap drops its own
  // there); the card itself is the panel's.
  assert.ok(js.includes('"@media(max-width:720px){#sec-mis-pacientes .cnt-toolbar{margin-left:var(--adm-gutter);margin-right:var(--adm-gutter);}"'));
  assert.ok(js.includes('"#sec-mis-pacientes .cnt-table.tbl-cards{--card-inset:var(--adm-gutter);}}"'));
  assert.doesNotMatch(js, /@media\(max-width:720px\)\{[^"]*thead/);
  // 2026-11-29: the summary is the line about the person — on a phone it is shown whole,
  // right under the name, never dropped.
  assert.match(js, /\{ key: "paciente",[^\n]*card: "title" \}/);
  assert.match(js, /\{ key: "resumen",[^\n]*card: "line" \}/);
  assert.doesNotMatch(js, /key: "resumen",[^\n]*card: "hide"/);
});

test('patient name and DNI remain separate table data cells', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /\{ key: "paciente"[\s\S]*\{ key: "dni"/);
  assert.match(js, /paciente: function \(p\)[\s\S]*?dni: function \(p\)/);
});

// ui-expert 16.11: at 1440 «Próximo turno» read «Mañana, martes 1…». The two
// dates are measured at the table's natural width, carry no `max` cap and no
// `clip`, and in the fitted table they wrap instead of taking an ellipsis.
test('the two date columns are never capped or clipped: day and hour stay readable', () => {
  const js = readFileSync(jsPath, 'utf8');
  for (const key of ['turno', 'entrevista']) {
    const decl = js.match(new RegExp('\\{ key: "' + key + '",[^\\n]*\\}'));
    assert.ok(decl, key);
    assert.doesNotMatch(decl[0], /\bmax:|\bclip:/, key);
    assert.match(decl[0], /\bflex: 1, envuelve: true\b/, key);
  }
  assert.match(js, /medirClase: "dp-measuring"/);
  const css = readFileSync(join(ROOT, 'static', 'root', 'admin-direct.css'), 'utf8');
  assert.match(css, /#dp-table\.dp-measuring \.cnt-table\{table-layout:auto!important;width:auto!important;\}/);
  assert.match(css, /#dp-table \.cnt-table\.tbl-encajada td:is\(\[data-col='turno'\],\[data-col='entrevista'\]\)\{white-space:normal;text-overflow:clip;\}/);
});

// Usability study 2026-10-15 (D5): two doctors looked for a place to type a
// DNI in «Mis pacientes» and found none.
test('the roster has the same DNI/name search as Pacientes, matching DNI digits and name words', async () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /search: \{ id: "dp-q", placeholder: T\("admin\.queue\.patients\.search_placeholder"/);
  assert.match(js, /admin\.queue\.patients\.search_placeholder/);
  const { filtrarPacientes } = await import('../static/platform/admin-doctor-patients.mjs');
  const items = [{ dni: '30002329', nombre: 'Facundo Acosta' }, { dni: '30003014', nombre: 'Zoe Aguirre' },
    { dni: '99000001', nombre: 'Sofía Herrera' }];
  assert.deepEqual(filtrarPacientes(items, '30.002.329').map(p => p.nombre), ['Facundo Acosta']);
  assert.deepEqual(filtrarPacientes(items, '3014').map(p => p.nombre), ['Zoe Aguirre']);
  assert.deepEqual(filtrarPacientes(items, 'sofia').map(p => p.nombre), ['Sofía Herrera']);
  assert.deepEqual(filtrarPacientes(items, 'aguirre zoe').map(p => p.nombre), ['Zoe Aguirre']);
  assert.equal(filtrarPacientes(items, '').length, 3);
  assert.equal(filtrarPacientes(items, 'nadie').length, 0);
});

test('the list filters answer a doctor\'s questions: appointment soon, attendance, last appointment, interview', async () => {
  const { filtrarPorCampos } = await import('../static/platform/admin-doctor-patients.mjs');
  const hoy = '2026-11-29';
  const items = [
    { nombre: 'Hoy', proximo_turno: { fecha: '2026-11-29T16:20:00-03:00' }, ranking: { banda: 'viene-siempre', ultimo: '2026-11-20' }, ultimo_turno: '2026-11-20', ultima_entrevista: { id: 1 } },
    { nombre: 'Semana', proximo_turno: { fecha: '2026-12-05T08:20:00-03:00' }, ranking: { banda: 'falta-seguido', ultimo: '2026-11-25' }, ultimo_turno: '2026-03-02' },
    { nombre: 'Lejos', proximo_turno: { fecha: '2026-12-20T08:20:00-03:00' }, ranking: { banda: 'falta-a-veces', ultimo: '2026-10-10' }, ultimo_turno: '2026-10-10' },
    { nombre: 'Sin', ranking: null }
  ];
  const names = f => filtrarPorCampos(items, f, hoy).map(p => p.nombre);
  assert.deepEqual(names({ turno: 'hoy' }), ['Hoy']);
  assert.deepEqual(names({ turno: 'semana' }), ['Hoy', 'Semana']);
  assert.deepEqual(names({ turno: 'sin' }), ['Sin']);
  assert.deepEqual(names({ asistencia: 'sin-historial' }), ['Sin']);
  assert.deepEqual(names({ asistencia: 'falta-seguido' }), ['Semana']);
  assert.deepEqual(names({ visita: 'mes' }), ['Hoy']);
  assert.deepEqual(names({ visita: 'lejos' }), ['Semana']);
  assert.deepEqual(names({ entrevista: 'con' }), ['Hoy']);
  assert.deepEqual(names({ entrevista: 'sin' }), ['Semana', 'Lejos', 'Sin']);
  // Filters add up; an empty value is no filter.
  assert.deepEqual(names({ turno: 'semana', entrevista: 'sin' }), ['Semana']);
  assert.deepEqual(names({ turno: '', visita: '' }), ['Hoy', 'Semana', 'Lejos', 'Sin']);
  // The selects live in the shared filter row, so the phone folds them behind the funnel.
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /Filters\.toolbarHtml\(\{\s*name: "dp-toolbar",\s*search: \{[^}]*\},\s*filters: filtrosHtml\(\),\s*tools: tools\s*\}\)/);
  assert.match(js, /Filters\.select\(\{/);
  // Offered by the shared rule; one not offered is not drawn (no empty funnel on the phone).
  assert.match(js, /Filters\.offerFilter\(cuenta, !!STATE\.f\[f\.key\], STATE\.items\.length\)/);
  assert.doesNotMatch(js, /showIfChoice/);
});
