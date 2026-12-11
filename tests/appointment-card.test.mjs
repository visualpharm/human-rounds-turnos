// The patient's appointment is ONE component (the product owner, 2026-11-29:
// today's turno showed less than tomorrow's because each state had a markup of
// its own). `static/platform/appointment-card.mjs` `create(env).cardHtml()`
// draws it wherever the patient sees an appointment; the state (today,
// upcoming, pending, previous) is data of that one function.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { card, Dates } from './lineage/appointment-card.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');
const count = (src, needle) => src.split(needle).length - 1;

const hoy = Dates.hoyIsoInstalacion();
const C = card({ esc: String, centers: { hospital: { name: 'Hospital', address: 'Shaw 255' } } });
const base = {
  id: 7, servicio_id: 'cardio', servicio_nombre: 'Cardiologia', centro_slug: 'hospital',
  medico_asignado: 'Dra. Ana Paz', medico_asignado_id: 'ana', consultorio: 'Consultorio 5',
};
const ROWS = {
  todayPast: { ...base, estado: 'aprobada', turno_dt: hoy + 'T00:01:00-03:00', turno_pasado: true },
  todayAhead: { ...base, estado: 'aprobada', turno_dt: hoy + 'T23:59:00-03:00', turno_pasado: false },
  upcoming: { ...base, estado: 'aprobada', turno_dt: '2031-01-05T09:00:00-03:00', turno_pasado: false },
  pending: { ...base, estado: 'pendiente', medico_asignado: null, preferencia_horario: 'A la manana' },
  previous: { ...base, estado: 'aprobada', turno_dt: '2020-01-05T09:00:00-03:00', turno_pasado: true },
  cancelled: { ...base, estado: 'cancelada', cancelada_por: 'paciente', turno_pedido: '2020-01-05T09:00' },
};
const html = (k) => C.cardHtml(ROWS[k], { idx: 0 });

test('the state is data of the one card: today, upcoming, pending, previous', () => {
  assert.deepEqual(Object.keys(ROWS).map((k) => C.state(ROWS[k])),
    ['today', 'today', 'upcoming', 'pending', 'previous', 'previous']);
  for (const k of Object.keys(ROWS)) {
    const h = html(k);
    assert.ok(h.startsWith('<section class="req '), k + ' is the one section');
    assert.ok(h.includes('req-st-' + C.state(ROWS[k])) && h.includes('data-state="' + C.state(ROWS[k]) + '"'));
    // the same skeleton at every weight
    for (const part of ['class="pt-top"', 'class="pt-txt"', 'pt-title']) assert.ok(h.includes(part), k + ' has ' + part);
  }
});

test("today's turno says where to go and how, before and after its hour", () => {
  for (const k of ['todayPast', 'todayAhead']) {
    const h = html(k);
    assert.ok(h.includes('Shaw 255'), k + ': the address');
    assert.ok(h.includes('Consultorio 5'), k + ': the room');
    assert.ok(h.includes('data-llegar') && h.includes('href="/center/hospital"'), k + ': the way there, on our own page');
  }
  // still ahead: everything tomorrow's has
  const ahead = html('todayAhead'), next = html('upcoming');
  for (const act of ['data-cancel', 'data-cambiar', 'pt-calendar-link', 'data-llegar']) {
    assert.ok(next.includes(act), 'upcoming has ' + act);
    assert.ok(ahead.includes(act), 'today has ' + act + ' as upcoming does');
  }
  // a turno loaded from HSI cannot be moved here, and still says how to get there
  const imported = C.cardHtml({ ...ROWS.upcoming, hsi_imported: true }, { idx: 0 });
  assert.ok(imported.includes('data-llegar') && !imported.includes('data-cancel'));
  // the history names the doctor without a link (the page may be gone)
  assert.ok(!html('previous').includes('href="/doctor/'));
  assert.ok(next.includes('href="/doctor/ana"'));
  // past its hour there is nothing left to cancel or move
  const past = html('todayPast');
  assert.ok(!past.includes('data-cancel') && !past.includes('data-cambiar'));
});

test("today's turno after its hour is a state of its own: said as past, nothing to put on a calendar", () => {
  const past = html('todayPast'), ahead = html('todayAhead');
  assert.ok(past.includes('req-today-after') && past.includes('data-phase="after"'));
  assert.match(past, /<div class="pt-cuando">Fue a las [^<]+<\/div>/);
  assert.ok(!past.includes('pt-calendar-link'));
  assert.ok(!ahead.includes('req-today-after') && !ahead.includes('data-phase') && !ahead.includes('Fue a las'));
  assert.ok(!html('previous').includes('req-today-after'));
  const css = read('static/platform/appointment-card.mjs');
  assert.match(css, /\.req-today-after \.pt-cuando\{font-size:var\(--fs-body\);/);
});

test('a card standing alone (no «Hoy» heading above it) says the day of today\'s turno and leaves the anchor to «Mis turnos»', () => {
  const inList = html('todayAhead');
  const alone = C.cardHtml(ROWS.todayAhead, { standalone: true });
  assert.match(inList, /<div class="pt-cuando">23:59<\/div>/);
  assert.match(inList, /id="turno-7"/);
  assert.match(alone, /<div class="pt-cuando">[^<]*\S[^<]*23:59<\/div>/);
  assert.doesNotMatch(alone, /<div class="pt-cuando">23:59<\/div>|id="turno-/);
});

test('«Al calendario» is one element, and «Cómo preparar» is a line of its own, never a button of the row', () => {
  const src = read('static/platform/appointment-card.mjs');
  assert.equal(count(src, 'class="pt-calendar-link"'), 1);
  assert.equal(count(src, 'req-pref-cal') + count(src, 'req-btn-xs') + count(src, 'req-btn-sm'), 0);
  // the same element on a request still waiting and on a confirmed turno
  const link = '<a class="pt-calendar-link" href="/api/appointment/7.ics">';
  assert.ok(html('upcoming').includes(link));
  assert.ok(C.cardHtml({ ...ROWS.pending, hold: { dia: '2031-01-05', hora: '09:00' } }, { idx: 0 }).includes(link));
  const Prep = { ayuno: () => ({ hay: false }), antes: (e) => e.antes || [], traer: () => [] };
  const P = card({ esc: String, prep: Prep });
  const h = P.cardHtml({ ...ROWS.upcoming, preparacion: [{ antes: ['Veni en ayunas.'] }] }, { idx: 0 });
  const acts = h.slice(h.indexOf('<div class="pt-acts">'), h.indexOf('<div class="pt-prep">'));
  assert.ok(acts && !acts.includes('data-exp'));
  assert.match(h, /<div class="pt-prep"><button type="button" class="req-expand" data-exp>/);
});

test('a previous appointment is the same card without the future actions, with a way to ask again', () => {
  for (const k of ['previous', 'cancelled']) {
    const h = html(k);
    assert.ok(h.includes('data-again'), k);
    for (const act of ['data-cancel', 'data-cambiar', 'data-llegar', 'pt-calendar-link']) assert.ok(!h.includes(act), k + ' has no ' + act);
  }
});

test('the account draws every appointment with the one function', () => {
  const src = read('static/platform/account-requests.mjs');
  assert.equal(count(src, 'Card.cardHtml('), 1, 'one call draws every row of the list');
  // no markup of its own for a card left behind
  for (const gone of ['function richCardHtml', 'function mutedCardHtml', 'class="req ', "class=\"pt-top\"", 'class="req-head"']) {
    assert.equal(count(src, gone), 0, gone);
  }
  // and the card module has ONE function that opens the card
  const mod = read('static/platform/appointment-card.mjs');
  assert.equal(count(mod, '<section class="req '), 1);
});

test('every surface where a patient sees their own appointment calls the one card', () => {
  // Confirmá and the receipt (the wizard), «Mis turnos», «Mis animales».
  const SURFACES = {
    'app/modules/turnos/service.mjs': 'C.cardHtml(borrador,',
    'static/platform/account-requests.mjs': 'Card.cardHtml(',
    'static/platform/account-animals.mjs': 'Card.cardHtml(',
  };
  for (const [file, call] of Object.entries(SURFACES)) assert.ok(count(read(file), call) >= 1, file + ' calls ' + call);
  assert.equal(count(read('app/modules/turnos/service.mjs'), '.cardHtml('), 1, 'Confirmá');
  // the receipt is the card's own receiptHtml(), which calls cardHtml()
  assert.equal(count(read('app/modules/turnos/service.mjs'), '.receiptHtml('), 1, 'the receipt');
  // the markups they had of their own are gone, with their styles
  const GONE = {
    'app/modules/turnos/service.mjs': ['class="wz-turno"', 'wz-success-summary', 'wz-success-cal', 'wz-success-wl',
      '.wz-cuando{', '.wz-hora{', '.wz-line{', '.wz-quien{', '.wz-donde{', 'CAL_ICO'],
    'static/platform/account-animals.mjs': ['<a href="#turnos">'],
  };
  for (const [file, needles] of Object.entries(GONE)) {
    const src = read(file);
    for (const needle of needles) assert.equal(count(src, needle), 0, file + ': ' + needle);
  }
});

test('Confirmá: the draft card names nothing as a link and keeps the wizard\'s own «Cambiar»', () => {
  const it = { ...base, estado: undefined, turno_dt: '2031-01-05T09:00', medico_foto_style: '' };
  const h = C.cardHtml(it, {
    state: 'draft', when: 'Lunes 5, 09:00', whom: false,
    whenAction: '<button id="wz-change-time">Cambiar día u hora</button>',
    placeAction: '<button id="wz-change-centro">Cambiar centro</button>',
  });
  assert.ok(h.includes('req-st-draft'));
  assert.ok(h.includes('<div class="pt-cuando">Lunes 5, 09:00</div><button id="wz-change-time">'), 'the change sits under the date');
  assert.ok(/pt-centro-plain">[^<]*<\/span><button id="wz-change-centro">/.test(h),
    'the center change stands beside the center name, before the address (one line less on a phone)');
  assert.ok(!h.includes('<a '), 'no link leaves the wizard: ' + h);
  for (const act of ['pt-footer', 'data-cancel', 'pt-calendar-link', 'data-wl', 'pt-prep']) assert.ok(!h.includes(act), 'no ' + act);
  assert.ok(h.includes('Dra. Ana Paz') && h.includes('Shaw 255'));
  // the title already names the doctor: the name line goes, the portrait stays
  const sprite = "background-image:url('/avatar-sprite/abc.webp');background-size:400% 100%;background-position:33% 0";
  const named = C.cardHtml({ ...it, medico_foto_style: sprite }, { state: 'draft', doctorNamed: true });
  assert.ok(!named.includes('Dra. Ana Paz'));
  assert.ok(named.includes('class="pt-av pt-av-sprite"') && named.includes(sprite));
  // never initials in the wizard (decision 2026-11-19): no portrait, no face
  const none = C.cardHtml(it, { state: 'draft' });
  assert.ok(!none.includes('pt-av-init') && none.includes('pt-ico'));
  // a portrait style that is not a same-site background is dropped
  for (const bad of ['background-image:url(https://evil.example/x.png)', 'color:red', 'background-image:url(\'/a.png\')"><script>']) {
    assert.ok(!C.cardHtml({ ...it, medico_foto_style: bad }, { state: 'draft' }).includes('pt-av-sprite'), bad);
  }
});

test('the receipt: no actions, the «Avisame…» place of a concrete time, the center decides when asked', () => {
  const pend = { ...base, estado: 'pendiente', medico_asignado: null, medico_asignado_id: null,
    hold: { dia: '2031-01-05', hora: '09:00' }, preferencia_horario: 'Lunes 5, 09:00' };
  const h = C.cardHtml(pend, { actions: false, waitlist: true, whom: false, assignedByCenter: true });
  assert.ok(h.includes('<div class="pt-wl" data-wl></div>'));
  assert.ok(!h.includes('pt-acts') && !h.includes('pt-prep'));
  assert.ok(h.includes('El profesional lo asigna el centro.'));
  assert.ok(h.includes('Pediste: ') && h.includes('pt-calendar-link'), 'a held time goes to the calendar as in «Mis turnos»');
  assert.ok(!C.cardHtml(pend, { actions: false, waitlist: true, assignedByCenter: false }).includes('lo asigna el centro'));
  // no concrete time: nothing to bring forward
  const sinHora = { ...pend, hold: null, preferencia_horario: '' };
  assert.ok(!C.cardHtml(sinHora, { actions: false, waitlist: true, when: 'Te contactamos' }).includes('data-wl'));
  assert.ok(C.cardHtml(sinHora, { actions: false, when: 'Te contactamos' }).includes('<div class="pt-cuando">Te contactamos</div>'));
  // a confirmed turno says its whole date and keeps «Al calendario» under it
  const ok = C.cardHtml(ROWS.upcoming, { actions: false, waitlist: true, whom: false, when: 'Sabado 5 de enero, 09:00' });
  assert.ok(ok.includes('Sabado 5 de enero, 09:00</div><a class="pt-calendar-link"'));
  assert.ok(ok.includes('data-wl') && ok.includes('Confirmado'));
});

test('«Mis animales»: who it is for is the heading, the turn is managed in «Mis turnos»', () => {
  const it = { ...ROWS.upcoming, animal_nombre: 'Toby' };
  assert.ok(C.cardHtml(it, {}).includes('Animal: Toby'));
  const h = C.cardHtml(it, { whom: false, manage: '/my-requests?turno=7' });
  assert.ok(!h.includes('Animal: Toby'));
  assert.ok(h.includes('data-llegar') && h.includes('<a class="req-btn" data-manage href="/my-requests?turno=7">'));
  assert.ok(h.includes('Cambiar o cancelar'));
  for (const act of ['data-cancel', 'data-cambiar', 'data-wl', 'pt-prep']) assert.ok(!h.includes(act), 'no ' + act);
});

test('round 25 J6: Confirmá already fetches the icons its receipt draws, so no circle is empty', () => {
  const src = read('static/platform/appointment-card.mjs');
  const wizard = read('app/modules/turnos/service.mjs');
  const files = (h) => [...new Set([...h.matchAll(/mask-image:url\(\/static\/icons\/([a-z0-9-]+\.svg)\)/g)].map((m) => m[1]))];
  // the row Confirmá draws, with and without a doctor of its own
  for (const medico of ['Dra. Ana Paz', null]) {
    const fila = { ...base, medico_asignado: medico, medico_asignado_id: medico ? 'ana' : null,
      estado: 'pendiente', turno_dt: '2031-01-05T09:00' };
    // the receipt service.mjs draws, whichever way the request ends
    const receipts = [
      C.receiptHtml({ ...fila, turno_dt: null, hold: { dia: '2031-01-05', hora: '09:00' } }, { assignedByCenter: !medico }),
      C.receiptHtml({ ...fila, estado: 'aprobada' }, { when: 'Lunes 5 de enero, 09:00' }),
      C.receiptHtml({ ...fila, turno_dt: null }, { when: 'El centro confirma la fecha' }),
    ];
    const pintados = [...new Set(receipts.flatMap(files))].sort();
    // the list IS what those receipts paint: nothing missing, nothing kept by hand
    assert.deepEqual(C.receiptIcons(fila).slice().sort(), pintados, 'medico=' + medico);
    assert.ok(pintados.includes('clock-sf-regular.svg') && pintados.includes('calendar-plus-sf-regular.svg'));
  }
  assert.doesNotMatch(src, /RECEIPT_ICONS|pt-warm/);
  // a receipt is this card with the receipt's options, in one place
  assert.equal(C.receiptHtml(ROWS.upcoming, { when: 'x' }),
    C.cardHtml(ROWS.upcoming, { actions: false, waitlist: true, whom: false, standalone: true, when: 'x' }));
  assert.match(wizard, /C\.receiptHtml\(fila, \{/);
  assert.doesNotMatch(wizard, /standalone: true/);

  // the fetch is a real one: an image request per file, once
  const pedidos = [];
  const antes = globalThis.Image;
  globalThis.Image = class { set src(v) { pedidos.push(v); } };
  try {
    const fila = { ...base, estado: 'pendiente', turno_dt: '2031-01-05T09:00' };
    const una = card({ esc: String, centers: {} });
    const lista = una.warmReceipt(fila);
    assert.deepEqual(pedidos.slice().sort(), una.receiptIcons(fila).map((f) => '/static/icons/' + f).sort());
    assert.deepEqual(lista, una.receiptIcons(fila));
    una.warmReceipt(fila);
    card({ esc: String, centers: {} }).warmReceipt(fila);
    assert.equal(pedidos.length, lista.length, 'no file is asked for twice');
  } finally {
    globalThis.Image = antes;
  }
  // where there is no Image (a server render) it is a no-op, never a throw
  assert.doesNotThrow(() => C.warmReceipt({ ...base, estado: 'pendiente' }));
  // Confirmá asks for them when it paints the draft; the draft's markup carries nothing extra
  assert.match(wizard, /C\.cardHtml\(borrador, \{\s*state: "draft"[\s\S]{0,800}if \(C\) C\.warmReceipt\(borrador\);/);
  assert.ok(!C.cardHtml({ ...base, estado: 'pendiente' }, { state: 'draft' }).includes('aria-hidden="true"><span class="mt-ico"'));
});

test('nobody else opens the card\'s markup by hand', () => {
  const offenders = [];
  const scan = (dir) => {
    for (const entry of fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
      const rel = path.join(dir, entry.name);
      if (entry.isDirectory()) { scan(rel); continue; }
      if (!/\.(mjs|js|html|py)$/.test(entry.name) || rel === 'static/platform/appointment-card.mjs') continue;
      const src = read(rel);
      if (src.includes('class="req req-') || src.includes('class="pt-top"')) offenders.push(rel);
    }
  };
  ['static/platform', 'app/modules', 'app/patient_web', 'app/cuentas', 'templates'].forEach(scan);
  assert.deepEqual(offenders, []);
});
