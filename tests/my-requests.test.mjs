// Guardas de fuente sobre my-requests.js: el botón "Cancelar solicitud" de la
// tarjeta pendiente tiene que ser un botón de PELIGRO chico/rojo — nunca un
// link de texto plano (el detalle aparte, /request/<id>, se retiró el
// 2026-08-01: todo lo que hacía vive ahora en la tarjeta) — y la tarjeta
// "Anteriores" (mutedCardHtml) nunca vuelve a unir médico+centro con " · "
// (ui-rules). Mismo patrón estático que entrevista-qr.test.mjs.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { card, Cards } from './lineage/appointment-card.mjs';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const js = readFileSync(join(ROOT, 'static/platform/account-requests.mjs'), 'utf8');
// The card itself lives in platform/appointment-card.mjs (one markup for every
// state): what it draws is asserted on the REAL module's output and stylesheet.
const cardJs = readFileSync(join(ROOT, 'static/platform/appointment-card.mjs'), 'utf8');
const css = Cards.css;
const Card = card({ dates: null, prep: null, centers: { hospital: { name: 'Hospital', address: 'Av. Shaw 250' } } });
const draw = (it) => Card.cardHtml(it, { idx: 0 });
const APROBADA = { id: 7, estado: 'aprobada', servicio_id: 'svc', servicio_nombre: 'Cardiología', centro_slug: 'hospital',
  medico_asignado: 'Dra. Uno', turno_dt: '2031-03-04T09:00:00-03:00', turno_pasado: false };
const PENDIENTE = { id: 8, estado: 'pendiente', servicio_id: 'svc', servicio_nombre: 'Cardiología', centro_slug: 'hospital',
  medico_pedido: 'Dra. Dos', preferencia_horario: 'Dra. Dos · martes 4 a las 9', hold: { dia: '2031-03-04', hora: '09:00' } };
const ANTERIOR = { ...APROBADA, turno_dt: '2021-03-04T09:00:00-03:00', turno_pasado: true };

test('cancelar una solicitud pendiente: botón de peligro chico/rojo, nunca un link de texto plano', () => {
  // pendiente: "Cancelar solicitud"; aprobada activa: "Cancelar turno" —
  // mismo botón (req-btn-danger req-btn-cancel), nunca un link de texto plano.
  // Entre el tag y el texto sólo va el ícono.
  assert.match(draw(PENDIENTE), /<button type="button" class="req-btn req-btn-danger req-btn-cancel" data-cancel>(?:<span[^>]*><\/span>)?Cancelar solicitud<\/button>/);
  assert.match(draw(APROBADA), /<button type="button" class="req-btn req-btn-danger req-btn-cancel" data-cancel>(?:<span[^>]*><\/span>)?Cancelar turno<\/button>/);
  assert.doesNotMatch(cardJs + js, /class="stz-link" data-cancel/);
});

test('tarjetas "Anteriores": médico y centro en líneas separadas, nunca unidos con " · "', () => {
  const html = draw(ANTERIOR);
  assert.match(html, /^<section class="req req-muted /);
  assert.match(html, /<div class="pt-medico">Dra\. Uno<\/div><div class="pt-lugar"><a class="pt-centro" href="\/center\/hospital">Hospital<\/a><\/div>/,
    'con quién y dónde son DOS líneas separadas');
  assert.doesNotMatch(html, / · /);
  // The animal of a Zoonosis booking is a third fact on its own line, only when the booking names one.
  assert.doesNotMatch(html, /Animal:/);
  const conAnimal = draw({ ...ANTERIOR, animal_nombre: 'Firulais' });
  assert.match(conAnimal, /<div class="pt-medico">Animal: Firulais<\/div><div class="pt-medico">Dra\. Uno<\/div><div class="pt-lugar">/);
  assert.doesNotMatch(conAnimal, / · /);
});

test('la entrevista se abre en un panel lateral sin navegar fuera de Mi cuenta', () => {
  assert.match(js, /function openInterviewSide\(url, actualizar\)/);
  assert.match(js, /embed=1/);
  // The card carries the interview's address; the list opens it in the side panel.
  assert.match(js, /openInterviewSide\(ivBtn\.getAttribute\("data-entrevista"\), ivBtn\.getAttribute\("data-actualizar"\) === "1"\)/);
  const con = (completada) => draw({ ...APROBADA, entrevista: { ofrecer: true, url: '/interview/abc', completada } });
  assert.match(con(false), /<button type="button" class="req-btn req-btn-primary" data-entrevista="\/interview\/abc" data-actualizar="0">Contar síntomas<\/button>/);
  assert.match(con(true), /data-entrevista="\/interview\/abc" data-actualizar="1">Actualizar síntomas<\/button>/);
  assert.doesNotMatch(con(true), /<a [^>]*href="\/interview/, 'never a link that leaves the account');
  assert.doesNotMatch(js + cardJs, /data-reprogramar/);
});

test('lista de espera y controles secundarios no compiten con el único primario', () => {
  // Review 2026-11-15: the waitlist sits on its own row, left-aligned, in dark ink;
  // secondary buttons are dark too (grey read as disabled).
  // round 23 J2: «Listo, te avisamos…» goes UNDER the checkbox, not beside it
  assert.match(css, /\.pt-wl\{display:flex;flex-direction:column;align-items:flex-start;\}/);
  // Their look is the one patient pair of human-rounds.css (2026-11-30).
  const shared = readFileSync(join(ROOT, 'static/root/human-rounds.css'), 'utf8');
  assert.match(shared, /:is\([^)]*\.req-btn-primary[^)]*\)\{\s*background:var\(--btn-bg,var\(--accent\)\)/);
  assert.match(shared, /:is\([^)]*\.req-btn,[^)]*\.ms-feed-link[^)]*\)\{\s*background:var\(--btn2-bg,var\(--panel\)\);color:var\(--btn2-fg,var\(--text\)\)/);
  assert.match(js, /font-size:var\(--fs-body\);line-height:21px;color:var\(--text\);cursor:pointer;/);
});

test('en el teléfono los botones conservan su ancho: cancelar nunca iguala al primario', () => {
  for (const src of [js, cardJs]) {
    assert.doesNotMatch(src, /\.pt-acts\{flex-direction:column;align-items:stretch/);
    assert.doesNotMatch(src, /\.req-acts\{flex-direction:column;align-items:stretch/);
    assert.doesNotMatch(src, /\.mt-confirm\{align-items:stretch/);
  }
});

test('las tarjetas no traen íconos dibujados a mano: archivos de Icons8 por máscara', () => {
  assert.doesNotMatch(js, /<svg/);
  assert.doesNotMatch(cardJs, /<svg/);
  for (const f of ['clock', 'error', 'refresh', 'plus', 'marker', 'cancel', 'expand-arrow', 'calendar', 'calendar-plus']) {
    assert.ok((js + cardJs).includes(`"${f}-sf-regular.svg"`), f);
  }
  // …and what a card draws is the mask, pointing at the file.
  for (const html of [draw(APROBADA), draw(PENDIENTE), draw(ANTERIOR), draw({ ...PENDIENTE, estado: 'rechazada' })]) {
    assert.doesNotMatch(html, /<svg/);
    assert.match(html, /<span class="mt-ico" aria-hidden="true" style="[^"]*mask-image:url\(\/static\/icons\/[a-z-]+-sf-regular\.svg\)/);
  }
});

test('el turno prioriza servicio y mantiene fecha + calendario en una sola línea', () => {
  const html = draw(APROBADA);
  assert.match(html, /<div class="pt-txt"><span class="pt-title">Cardiología<\/span>/, 'the service is the title');
  assert.doesNotMatch(cardJs, /next_appointment_title/);
  assert.match(html, /<div class="pt-when"><div class="pt-when-row"><div class="pt-cuando">[^<]+<\/div><a class="pt-calendar-link" href="\/api\/appointment\/7\.ics">/);
  assert.doesNotMatch(html, /class="req-btn req-btn-xs" href="\/api\/appointment/);
});

test('la solicitud pendiente agrupa fecha solicitada con calendario, sin aviso repetido', () => {
  const html = draw(PENDIENTE);
  // The state and the note are said once, under the section heading (renderList).
  assert.doesNotMatch(cardJs, /pt-pending-status|class="pt-note"|pending_note/);
  assert.doesNotMatch(html, /Te avisamos/);
  // The doctor is named as soon as it is known, confirmed or not.
  // The doctor the patient picked counts as known too (usability round 5, J66).
  assert.match(html, /<div class="pt-medico">Dra\. Dos<\/div>/);
  assert.match(draw({ ...PENDIENTE, medico_asignado: 'Dra. Tres' }), /<div class="pt-medico">Dra\. Tres<\/div>/);
  assert.match(html, /<div class="pt-pref-row"><div class="req-pref">Pediste: martes 4 a las 9<\/div><a class="pt-calendar-link" href="\/api\/appointment\/8\.ics">/,
    'the requested date must precede its calendar action in the same group');
  assert.doesNotMatch(html, /<div style="margin-top:11px;">/);
});

test('la tarjeta activa conserva jerarquía en el rail estrecho del chat', () => {
  assert.match(css, /\.pt-top\{display:grid;grid-template-columns:minmax\(0,1fr\) auto/);
  // Actions on one row, the waitlist always on the next (review 2026-11-15:
  // one card had it under the buttons, another to the right).
  assert.match(css, /\.pt-footer\{display:flex;flex-direction:column;align-items:flex-start/);
  // Stacks before the chat panel squeezes the title to nothing
  // («CardiologíaMiércoles…» glued together at a ~643px container with the
  // chat open): the date sits over «Al calendario», the header stacks at 640
  // and a long title wraps inside its own column. On a phone the portrait
  // keeps its column and every line shares the text's edge (round 7, J102).
  assert.match(css, /@container mt \(max-width:640px\)\{\.pt-top\{grid-template-columns:48px minmax\(0,1fr\);/);
  assert.match(css, /\.pt-when-row\{display:flex;flex-direction:column;align-items:flex-end/);
  assert.match(css, /\.pt-title\{[^}]*line-height:1\.12;hyphens:auto;overflow-wrap:break-word;\}/);
});

test('Mi cuenta pinta los turnos embebidos SIN repetir la consulta a /api/requests, y en UN solo pintado', () => {
  // preloaded evita el fetch de red a /api/requests (embebido por el
  // servidor) -- pero el pintado en sí espera a que loadServicios()/
  // loadCentros() resuelvan para tener nombre de servicio y dirección del
  // centro desde el vamos. Antes se pintaba dos veces (eager + de nuevo al
  // resolver el catálogo) y el segundo pintado, un host.innerHTML de
  // reemplazo total, le borraba a la persona cualquier interacción abierta
  // en la tarjeta -- el "¿Cancelar el turno? Sí/No" desaparecía a mitad de
  // click (bug real, 2026-08-05, ver tests/e2e/cancel-waitlist.spec.mjs).
  assert.match(js, /var preloaded = options\.requests/);
  const mountBlock = /if \(host\) \{[\s\S]*?\n  \}\n  function dispose/.exec(js);
  assert.ok(mountBlock, 'bloque de montaje (if (host) { ... })() no encontrado');
  const body = mountBlock[0];
  // preloaded: exactamente UNA llamada a renderList, disparada sólo después
  // de que el catálogo resuelve -- nunca una llamada eager seguida de otra.
  const renderCalls = (body.match(/renderList\(preloaded\)/g) || []).length;
  assert.equal(renderCalls, 1, 'renderList(preloaded) debe aparecer una sola vez -- nunca eager + de nuevo al resolver el catálogo');
  assert.match(body, /if \(Array\.isArray\(preloaded\)\) \{\s*Promise\.all\(\[catalogReady, datesReady, prepReady\]\)\.then\(function \(\) \{ renderList\(preloaded\); \}\)/);
  // The relationship wording (dependents.mjs) never gates the list.
  assert.doesNotMatch(body, /dependentsReady/);
  // Mientras se espera: título ya pintado y un esqueleto, nunca un "Cargando…"
  // a pantalla completa; con `options.catalogo` (del servidor) ni se espera.
  assert.match(body, /titleRowHtml\(false\)/);
  assert.match(body, /class="req-loading"/);
  assert.doesNotMatch(body, /host\.innerHTML = '<p/);
});

// nombreServicio: el pintado EAGER de arriba (renderList(preloaded) antes de
// que loadServicios() resuelva) corre con svcName todavía vacío — antes de
// esto, las dos tarjetas (richCardHtml/mutedCardHtml) caían
// directo a `it.servicio_id` crudo en ese momento, y si el fetch a
// /api/services era lento (o fallaba, tragado por el .catch de abajo) se
// quedaban mostrando el slug para siempre, sin ningún error en consola (bug
// real, demo, 2026-08-05: "medicina-general-riverside-clinic" en vez de "Medicina
// general" en Mis solicitudes). Un solo helper, un solo lugar donde puede
// volver a romperse.
function extractFn(name) {
  const re = new RegExp(`function ${name}\\([^)]*\\) \\{[\\s\\S]*?\\n  \\}`);
  const m = js.match(re);
  assert.ok(m, `función ${name} no encontrada`);
  return m[0];
}

function loadNombreServicio(svcName, svcNamesReady) {
  const code =
    `var svcName = ${JSON.stringify(svcName)};\n` +
    `var svcNamesReady = ${svcNamesReady};\n` +
    `function T(key, vars, fallback) { return fallback || key; }\n` +
    extractFn('humanizeId') + '\n' +
    extractFn('nombreServicio') + '\n' +
    'return {nombreServicio};';
  return new Function(code)().nombreServicio;
}

test('nombreServicio: catálogo aún cargando -> placeholder, NUNCA el slug', () => {
  const nombreServicio = loadNombreServicio({}, false);
  const it = { servicio_id: 'medicina-general-riverside-clinic' };
  const nombre = nombreServicio(it, 'Solicitud');
  assert.notEqual(nombre, 'medicina-general-riverside-clinic');
  assert.equal(nombre, '…');
});

test('nombreServicio: catálogo cargado y el id aparece -> el nombre real', () => {
  const nombreServicio = loadNombreServicio({ 'medicina-general-riverside-clinic': 'Medicina General' }, true);
  const it = { servicio_id: 'medicina-general-riverside-clinic' };
  assert.equal(nombreServicio(it, 'Solicitud'), 'Medicina General');
});

test('nombreServicio: catálogo cargado y el id NO aparece (borrado/otro pack) -> humanizado, no el slug', () => {
  const nombreServicio = loadNombreServicio({}, true);
  const it = { servicio_id: 'cardiologia-sampleton-hospital' };
  const nombre = nombreServicio(it, 'Solicitud');
  assert.notEqual(nombre, 'cardiologia-sampleton-hospital');
  assert.equal(nombre, 'Cardiologia sampleton hospital');
});

test('nombreServicio: fila importada de HSI (sin id, con servicio_nombre) no se toca', () => {
  const nombreServicio = loadNombreServicio({}, true);
  const it = { servicio_id: 'hsi-importado', servicio_nombre: 'Turno registrado en HSI' };
  assert.equal(nombreServicio(it, 'Solicitud'), 'Turno registrado en HSI');
});

test('loadServicios() marca svcNamesReady incluso si /api/services falla (nunca se queda "cargando" para siempre)', () => {
  assert.match(js, /\}\)\.catch\(function \(\) \{\}\)\.then\(function \(\) \{ svcNamesReady = true; \}\);/);
});

test('las dos tarjetas usan nombreServicio(), ninguna repite el fallback directo al id crudo', () => {
  // el patrón viejo (bug): resolvía a it.servicio_id sin ningún gate.
  assert.doesNotMatch(js, /svcName\[it\.servicio_id\]\s*\|\|\s*it\.servicio_nombre\s*\|\|\s*it\.servicio_id/);
  assert.doesNotMatch(cardJs, /svcName|it\.servicio_nombre\s*\|\|\s*it\.servicio_id/);
  // One card for every state, and it asks the host: account-requests hands it nombreServicio().
  assert.match(js, /Card = m\.create\(\{[\s\S]*?serviceName: nombreServicio,/);
  const conNombre = Cards.create({ serviceName: (it, fallback) => 'N(' + it.servicio_id + '|' + fallback + ')' });
  for (const it of [APROBADA, PENDIENTE, ANTERIOR]) {
    assert.match(conNombre.cardHtml(it, { idx: 0 }), /<span class="pt-title">N\(svc\|Solicitud\)<\/span>/);
  }
});

test('el título de la sección es el nombre de su pestaña: una sola clave, «Mis turnos»', () => {
  const m = /function titleRowHtml\(sinSacar\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(m, 'titleRowHtml debe existir');
  assert.match(m[0], /<h1 class="mt-h1">' \+ T\("account\.dash\.nav_turnos", null, "Mis turnos"\)/);
  assert.doesNotMatch(m[0], /account\.mine\.requests\.title/);
});
