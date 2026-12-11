import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

// The request a doctor's calendar opens used to be read-only: the desk, looking
// at a doctor's day, found no way to take an appointment out or move it (hospital
// meeting 2026-11-25). An approved appointment still ahead now carries
// «Reprogramar» and «Cancelar turno»; nothing else does.
const ROOT = path.join(path.dirname(fileURLToPath(import.meta.url)), '..');
const src = fs.readFileSync(path.join(ROOT, 'static/platform/admin-content.mjs'), 'utf8');
const body = src.slice(src.indexOf('function solicitudAccionable('), src.indexOf('function medDiaLabel('));
const T = (key, vars, fallback) => fallback;
const esc = s => String(s);
const render = new Function('T', 'esc', body + '; return solicitudAccionesHtml;')(T, esc);

const ahead = new Date(Date.now() + 3 * 864e5).toISOString();
const base = {id: 7, estado: 'aprobada', servicio_id: 'traumatologia', turno_dt: ahead};

test('an approved appointment ahead offers both moves', () => {
  const html = render(base);
  assert.match(html, /data-med-resched/);
  assert.match(html, /data-med-cancel/);
});

test('an overbooking can be cancelled but not moved', () => {
  const html = render({...base, sobreturno: true});
  assert.doesNotMatch(html, /data-med-resched/);
  assert.match(html, /data-med-cancel/);
});

test('a cancelled, past or marked appointment offers nothing', () => {
  assert.equal(render({...base, estado: 'cancelada'}), '');
  assert.equal(render({...base, estado: 'pendiente'}), '');
  assert.equal(render({...base, turno_dt: new Date(Date.now() - 864e5).toISOString()}), '');
  assert.equal(render({...base, asistencia: 'presente'}), '');
});

test('the card carries «Historial de cambios» from the ONE shared component, on the turno\'s own log', () => {
  assert.match(src, /import\("platform\/change-history\.mjs"\)|importStatic\("platform\/change-history\.mjs"\)/);
  assert.match(src, /medHistorial \? medHistorial\.boxHtml\(\) : ""/, 'the box sits in the card');
  assert.match(src, /medHistorial\.click\(e, medHistorialUrls\(s\.id\)\)/, 'its clicks go to the component');
  assert.match(src, /"\/api\/admin\/requests\/" \+ encodeURIComponent\(id\) \+ "\/changes"/);
  assert.doesNotMatch(src, /data-hist-restore/, 'no second copy of the history markup in the card');
});

test('the card wires both actions to the desk routes', () => {
  assert.match(src, /"\/api\/admin\/requests\/" \+ encodeURIComponent\(s\.id\) \+ "\/reschedule"/);
  assert.match(src, /"\/api\/admin\/requests\/" \+ encodeURIComponent\(s\.id\) \+ "\/cancel"/);
});

// Opened straight from the doctors screen the queue's catalog is not loaded, so the card showed the
// slug («medicina-general-riverside-clinic»). It now reads the service names itself before it renders.
test('the card names the service, never its slug, even when the queue catalog is not loaded', async () => {
  const names = src.slice(src.indexOf('var SVC_NOMBRES = null;'), src.indexOf('function fetchSolicitud('));
  const fetchStub = async () => ({ok: true, json: async () => ({servicios: [{id: 'medicina-general-riverside-clinic', nombre: 'Medicina general'}]})});
  const make = new Function('fetch', 'window', names + '; return {fetchServiceNames, servicioNombre};');
  const m = make(fetchStub, {});
  assert.equal(m.servicioNombre('medicina-general-riverside-clinic'), 'medicina-general-riverside-clinic', 'before the read: the old fallback');
  await m.fetchServiceNames();
  assert.equal(m.servicioNombre('medicina-general-riverside-clinic'), 'Medicina general');
  // A failed read keeps the fallback and does not throw.
  const broken = make(async () => { throw new Error('offline'); }, {});
  await broken.fetchServiceNames();
  assert.equal(broken.servicioNombre('x'), 'x');
  // The card renders only after the turno and the names are in.
  assert.match(src, /Promise\.all\(\[fetchSolicitud\(id\), fetchServiceNames\(\)\]\)/);
  assert.match(src, /var svcNom = servicioNombre\(s\.servicio_id\);/);
});

// The card opened only for turnos present in the queue's list (pending and recently decided): 36 of a
// doctor's 37 calendar turnos opened nothing. It now reads the turno by id, whatever the list holds.
test('the card reads its turno by id, never from the queue list', async () => {
  assert.doesNotMatch(src, /fetchSolicitudesTodas|SOLICITUDES_CACHE/, 'no list read left behind');
  const fn = src.slice(src.indexOf('function fetchSolicitud('), src.indexOf('function solCampoRows('));
  const calls = [];
  const make = new Function('fetch', 'afterSessionGate', fn + '; return fetchSolicitud;');
  const stub = async (url) => { calls.push(url); return {ok: true, status: 200, json: async () => ({solicitud: {id: 4242, estado: 'aprobada'}})}; };
  const read = make(stub, (res, next) => next());
  const s = await read(4242);
  assert.deepEqual(calls, ['/api/admin/requests/4242']);
  assert.equal(s.id, 4242, 'a turno outside any list opens');
  const gone = make(async () => ({ok: false, status: 404, json: async () => ({})}), (res, next) => next());
  await assert.rejects(gone(1), /bad-404/);
});

// Ivan 2026-11-25: the PERSON (DNI, phone, email) together and the TURNO (service, doctor, day and hour,
// state) together, told apart by spacing alone; no « · » and no rule between them.
test('the card head keeps the name alone, then two groups: the person and the turno', () => {
  const head = src.slice(src.indexOf('function solicitudModalHtml('), src.indexOf('var medHistorial = null;'));
  assert.doesNotMatch(head, /solmod-ids|solmod-contact/);
  assert.match(head, /class="solmod-group solmod-person"/);
  assert.match(head, /class="solmod-group solmod-svc"/);
  assert.match(head, /s\.email/, 'the email belongs with the person');
  assert.match(head, /s\.medico_nombre/, 'the doctor belongs with the turno');
  assert.match(head, /solmod-state/);
  assert.ok(head.indexOf('solmod-person') < head.indexOf('solmod-svc'), 'the person comes first');
  assert.doesNotMatch(head, / · /, 'no « · » separators in the card head: spacing does the job');
});

test('the card draws no rule between its blocks; «Historial» is a link, the two moves are panel buttons', () => {
  const css = fs.readFileSync(path.join(ROOT, 'static/root/admin-direct.css'), 'utf8');
  const qcss = fs.readFileSync(path.join(ROOT, 'static/platform/admin-queue.css'), 'utf8');
  for (const sel of ['.solmod-cancel', '.solmod-cancel + .solmod-hist', '.solmod-hist']) {
    const i = css.indexOf(sel + '{');
    if (i === -1) continue;
    assert.doesNotMatch(css.slice(i, css.indexOf('}', i)), /border/, sel + ' draws no line');
  }
  const sec = qcss.indexOf('.queue-card-sec{');
  assert.doesNotMatch(qcss.slice(sec, qcss.indexOf('}', sec)), /border/, 'the Síntomas block draws no line');
  const hist = fs.readFileSync(path.join(ROOT, 'static/platform/change-history.mjs'), 'utf8');
  const box = hist.slice(hist.indexOf('function boxHtml()'), hist.indexOf('function rowsHtml('));
  assert.match(box, /class="solmod-link" data-hist/);
  assert.doesNotMatch(box, /class="btn/, '«Historial» opens content: a link, not a button');
  assert.match(css, /\.solmod-link\{[^}]*border:0;[^}]*background:none;/);
  assert.match(css, /\.solmod-link\{[^}]*var\(--link/);
  const acc = src.slice(src.indexOf('function solicitudAccionesHtml('), src.indexOf('function medDiaLabel('));
  assert.match(acc, /class="btn btn-quiet" data-med-resched/);
  assert.match(acc, /class="btn btn-quiet" data-med-cancel/);
});

test('the buttons of the card are ONE row: «Historial» beside Reprogramar and Cancelar turno', () => {
  const css = fs.readFileSync(path.join(ROOT, 'static/root/admin-direct.css'), 'utf8');
  // The cancel box and the history box share a line; an open question or list takes the width back.
  assert.match(css, /\.solmod-cancel:has\(\+ \.solmod-hist\)\{display:inline-block;\}/);
  assert.match(css, /\.solmod-cancel \+ \.solmod-hist\{display:inline-block;/);
  assert.doesNotMatch(css, /:has\([^)]*:has\(/, 'no nested :has(), the browser drops the whole rule');
  assert.match(css, /white-space:nowrap/);
  const es = JSON.parse(fs.readFileSync(path.join(ROOT, 'locales/es/admin.queue.json'), 'utf8'));
  assert.equal(es['admin.queue.hist.boton'], 'Historial');
});

test('the panel buttons take the panel radius, scoped under the shell; the public token stays the pill', () => {
  const css = fs.readFileSync(path.join(ROOT, 'static/root/admin-direct.css'), 'utf8');
  const tokens = fs.readFileSync(path.join(ROOT, 'static/root/tokens.css'), 'utf8');
  assert.match(css, /:root\[data-theme="humanrounds"\]:has\(\.adm5-shell\)\{--btn-radius:10px;--adm-btn-radius:10px;\}/);
  assert.match(css, /:root\{--adm-btn-font:14px;--adm-btn-h:36px;--adm-btn-radius:var\(--btn-radius,8px\);\}/);
  assert.match(tokens, /--btn-radius:999px/);
});
