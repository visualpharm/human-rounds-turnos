/* Shared-computer account chooser (responsable del producto, 2026-08-09): in the "¿Para quién es
   la atención?" picker of the Confirmá step, the account holder appears by
   NAME (not "Me" — on a family computer "Me" does not say whose session is
   open), and someone who is neither the holder nor a dependent has a real
   way out: "Ingresá con otra cuenta", which ends the session and returns to
   THIS turn (slot included) after sign-in. */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const src = fs.readFileSync(join(ROOT, 'app/modules/turnos/service.mjs'), 'utf8');
const deps = fs.readFileSync(join(ROOT, 'static/platform/dependents.mjs'), 'utf8');

test('the patient picker shows the holder by name, with "Me" only as a last resort', () => {
  // personName(p) for every option; "Me" stays only as the fallback when the
  // session carries no name (personName returns "", never a dash — a
  // dependent without one is shown by DNI).
  // The holder is told by identity (p === u), not by place: the list holds only
  // who the service attends, so its first row may be a dependent (round 26, J3).
  assert.match(src, /var nom = personName\(p\);\s*\n\s*if \(!nom\) nom = p === u \? T\("service\.patient\.myself", null, "Yo"\) : "DNI " \+ formatDni\(p\.dni\);\s*\n[\s\S]{0,200}?return '<button type="button" class="wz-center-choice" data-i="' \+ i \+ '">' \+ esc\(nom\)/);
});

/* Usability round 5, #32: a dependent in the picker and in «Para …» carries
   the relationship the patient chose («Rosa Prueba · Madre»), from the ONE
   label dependents.mjs owns (vinculoMeta: empty for «otro»), never a second
   mapping in the wizard. */
test('the patient picker and the Confirmá sentence name the relationship of a dependent', () => {
  assert.match(deps, /function vinculoMeta\(v\)/);
  assert.match(deps, /export \{[^}]*vinculoMeta[^}]*\}/);
  assert.match(src, /function vinculoDe\(p\) \{[\s\S]{0,300}?Dependents\.vinculoMeta\(p\.vinculo\)/);
  // the holder never gets one; a dependent's goes after the name
  assert.match(src, /var rel = p === u \? "" : vinculoDe\(p\);/);
  assert.match(src, /esc\(nom\) \+ \(rel \? ", " \+ esc\(rel\) : ""\) \+ "<\/button>"/);
  assert.match(src, /var relHtml = paraHtml && paciente !== wiz\.usuario \? vinculoDe\(paciente\) : "";/);
  // the picker waits for the module that owns the label when a dependent is listed
  // (and, since round 26, when the service has an age limit: the same module owns who fits)
  assert.match(src, /if \(Dependents \|\| \(!\(deps \|\| \[\]\)\.length && !conLimiteDeEdad\(\)\)\) \{ paintPicker\(picker\); return; \}/);
  // no second relationship mapping in the wizard
  assert.doesNotMatch(src, /"Madre"/);
});

/* BEHAVIORAL (review of round 5): «Cambiar paciente» waits for dependents.mjs
   before it paints the picker. While that import is in flight the person can
   leave Confirmá or the step can re-render: the late answer must not paint
   over a step that is gone (the guard stepAgregarPaciente / stepElegirPaciente
   use), and a failed import paints the picker — names only — instead of
   throwing. The real click handler is pulled out of service.mjs and driven
   with stubs. */
function changeHandler() {
  const m = src.match(/change\.addEventListener\("click", function \(\) \{\n([\s\S]*?)\n      \}\);\n      function paintPicker\(picker\) \{/);
  assert.ok(m, 'could not find the «Cambiar paciente» click handler in service.mjs');
  return m[1];
}

function runChange({ deps, loaded, settle, ageLimit = false }) {
  const picker = { id: 'picker' };
  const world = {
    painted: [], attached: true, current: picker, pending: null,
    currentStep: 'confirm',
    Dependents: loaded ? {} : null,
    deps,
    conLimiteDeEdad: () => ageLimit,
    host: { contains: (n) => world.attached && n === picker },
    $: () => world.current,
    paintPicker: (p) => { world.painted.push(p); },
    loadDependents: () => {
      world.pending = new Promise((resolve, reject) => { world.settle = settle === 'reject' ? reject : resolve; });
      return world.pending;
    },
  };
  vm.runInNewContext('click = function () {\n' + changeHandler() + '\n};', world);
  world.click();
  return { world, picker };
}
const settled = () => new Promise((r) => setImmediate(r));

test('«Cambiar paciente» paints at once when no dependent is listed or the module is loaded', () => {
  let { world, picker } = runChange({ deps: [], loaded: false });
  assert.deepEqual(world.painted, [picker]);
  assert.equal(world.pending, null, 'no dependent to label: the module is not fetched');
  ({ world, picker } = runChange({ deps: [{ dni: '1' }], loaded: true }));
  assert.deepEqual(world.painted, [picker]);
});

test('«Cambiar paciente» of a service with an age limit waits for the module that owns who fits', async () => {
  const { world, picker } = runChange({ deps: [], loaded: false, ageLimit: true });
  assert.deepEqual(world.painted, [], 'nobody is listed before the age rule is there');
  world.settle({});
  await settled();
  assert.deepEqual(world.painted, [picker]);
});

test('«Cambiar paciente» paints after the module arrives, with the picker it found', async () => {
  const { world, picker } = runChange({ deps: [{ dni: '1' }], loaded: false });
  assert.deepEqual(world.painted, [], 'waits for the module that owns the label');
  world.settle({});
  await settled();
  assert.deepEqual(world.painted, [picker]);
});

test('a late module never paints the picker over a step that is gone', async () => {
  for (const leave of [
    (w) => { w.currentStep = 'horario'; },          // went back to another step
    (w) => { w.attached = false; },                 // the step was replaced
    (w) => { w.current = { id: 'another' }; },      // Confirmá was painted again
  ]) {
    const { world } = runChange({ deps: [{ dni: '1' }], loaded: false });
    leave(world);
    world.settle({});
    await settled();
    assert.deepEqual(world.painted, []);
  }
});

test('a failed import paints the picker without labels, and a stale one stays quiet', async () => {
  let { world, picker } = runChange({ deps: [{ dni: '1' }], loaded: false, settle: 'reject' });
  world.settle(new Error('import failed'));
  await settled();
  assert.deepEqual(world.painted, [picker]);
  ({ world, picker } = runChange({ deps: [{ dni: '1' }], loaded: false, settle: 'reject' }));
  world.currentStep = 'horario';
  world.settle(new Error('import failed'));
  await settled();
  assert.deepEqual(world.painted, []);
});

test('the picker paints names only while the relationship module is missing', () => {
  // vinculoDe is what the picker asks for the label: no module, no label, no throw.
  const m = src.match(/function vinculoDe\(p\) \{[\s\S]*?\n    \}/);
  assert.ok(m);
  const vinculoDe = vm.runInNewContext('var Dependents = null; (' + m[0] + ')', {});
  assert.equal(vinculoDe({ vinculo: 'madre' }), '');
});

test('"Ingresá con otra cuenta" sits in the picker, before Cancel', () => {
  const otra = src.indexOf('id="wz-paciente-otra-cuenta"');
  const cancelar = src.indexOf('id="wz-paciente-cancel"');
  assert.ok(otra > -1, 'missing the wz-paciente-otra-cuenta button');
  assert.ok(cancelar > -1, 'missing the wz-paciente-cancel button');
  assert.ok(otra < cancelar, 'the other-account link must come BEFORE Cancel');
  // reuses the control that already does this job: the picker's text link
  // (wz-change-link), not an invented new button.
  assert.match(src, /class="wz-change-link wz-center-cancel wz-center-otra" id="wz-paciente-otra-cuenta"/);
  // went through T() with the exact Spanish fallback.
  assert.match(src, /T\("service\.patient\.switch_account", null, "Ingresá con otra cuenta"\)/);
});

/* BEHAVIORAL: the switch-account link must end the session and come back to the
   SAME turn after sign-in, AND it must not pretend the switch succeeded when
   the logout request fails. Rather than assert on the source text, we pull the
   real click handler out of service.js and drive it with stubbed fetch +
   location, so the ok / non-ok / network-failure branches are exercised
   against the actual code. */
function extractHandlerBody() {
  const m = src.match(/otra\.disabled = true;[\s\S]*?\.catch\(function \(\) \{ otra\.disabled = false; \}\);/);
  assert.ok(m, 'could not find the switch-account click handler in service.js');
  // the handler fires the fetch chain but does not return it; surface it so the
  // test can await settlement after wrapping it in an IIFE.
  const withReturn = m[0].replace('fetch(', 'return fetch(');
  assert.equal(withReturn.match(/return fetch\(/g).length, 1, 'expected exactly one fetch call to anchor the chain');
  return withReturn;
}
const HANDLER_CODE = '(function (fetch, location, otra) { ' + extractHandlerBody() + ' })';

function makeLocation() {
  // assigning location.href is the "redirect"; capture it instead of navigating.
  let href = null;
  return {
    pathname: '/svc/clinica-familia',
    search: '?slot=abc%3A10',
    get href() { return href; },
    set href(v) { href = v; },
  };
}

async function runSwitch({ ok, status, reject }) {
  const location = makeLocation();
  const otra = { disabled: false };
  const fetchStub = reject
    ? () => Promise.reject(new Error('network down'))
    : () => Promise.resolve({ ok, status });
  const handler = vm.runInNewContext(HANDLER_CODE, {});
  await handler(fetchStub, location, otra);
  return { otra, location };
}

test('on a successful logout the handler redirects back to the same turn', async () => {
  const { otra, location } = await runSwitch({ ok: true, status: 200 });
  const volver = '/svc/clinica-familia?slot=abc%3A10';
  assert.equal(location.href, '/account?mode=login&next=' + encodeURIComponent(volver), 'did not redirect to login with the slot preserved');
  assert.equal(otra.disabled, true, 'control stays disabled while navigating away');
});

test('on a non-success response the handler does NOT redirect and keeps the session usable', async () => {
  // fetch only rejects on a network failure, so a 5xx (or 4xx) lands in the
  // success branch: it must NOT redirect as if the switch had worked. Restore
  // the control and leave the current session usable so the person can retry.
  const { otra, location } = await runSwitch({ ok: false, status: 500 });
  assert.equal(location.href, null, 'must not redirect as if the switch succeeded');
  assert.equal(otra.disabled, false, 'control must be restored so the person can retry');
});

test('on a network failure the handler does NOT redirect and keeps the session usable', async () => {
  const { otra, location } = await runSwitch({ reject: true });
  assert.equal(location.href, null, 'must not redirect when the request never reached the server');
  assert.equal(otra.disabled, false, 'control must be restored after a network error');
});

test('the dependent selector also shows the holder by name', () => {
  assert.match(deps, /\[p\.nombre,p\.apellido\]\.filter\(Boolean\)\.join\(" "\)\|\|T\("account\.mine\.dependents\.myself", null, "Yo"\)/);
});
