import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';

const serviceSrc = fs.readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
const readJson = (p) => JSON.parse(fs.readFileSync(new URL('../' + p, import.meta.url), 'utf8'));

test('el wizard pregunta si es para un hijo antes de mostrar el formulario cuando no es pediátrico', () => {
  // afterCuenta chequea SD.esPediatrico primero
  assert.match(serviceSrc, /var p = SD\.plan\(deps, servicio, wiz\.usuario\);[\s\S]{0,100}var pediatrico = SD\.esPediatrico\(servicio\);/);
  // cuando NO es pediátrico, la misma pregunta que tras crear la cuenta
  assert.match(serviceSrc, /\} else \{[\s\S]{0,160}stepOfrecerHijo\(pacienteElegido\);/);
  // cuando SÍ es pediátrico, va directo a stepAgregarPaciente con lede especial
  assert.match(serviceSrc, /if \(pediatrico\) \{[\s\S]{0,300}stepAgregarPaciente\(function \(dep\) \{ wiz\.paciente = dep \|\| wiz\.usuario; stepConfirm\(\); \}, T\("service\.who\.pediatric_lede"/);
  // ...con la página del servicio como salida (revisión de la ronda 26)
  assert.match(serviceSrc, /"\{servicio\} atiende a menores: agregalo para pedir el turno\."\), true\);/);
  assert.doesNotMatch(serviceSrc, /if \(p\.paso === "agregar"\) \{\s*stepAgregarPaciente\(function \(dep\) \{ wiz\.paciente = dep \|\| wiz\.usuario; stepConfirm\(\); \}\);/);
});

test('una sola pantalla «¿El turno es para otra persona?» para las dos entradas', () => {
  // revisión ronda 23: la copia stepOfrecerHijoParaFormulario se fundió en esta
  assert.doesNotMatch(serviceSrc, /stepOfrecerHijoParaFormulario/);
  assert.equal(serviceSrc.match(/function stepOfrecerHijo\(/g).length, 1);
  assert.match(serviceSrc, /function stepOfrecerHijo\(onDone, aviso\)/);
  // muestra los dos botones: la otra persona y "No, es para mí" (ronda 23 J7:
  // «Ahora no» escondía que el turno sale a nombre del titular)
  assert.match(serviceSrc, /T\("service\.dependent\.ask_other", null, "Sí, para un hijo u otra persona"\)/);
  assert.match(serviceSrc, /T\("service\.dependent\.ask_self", null, "No, es para mí"\)/);
  assert.doesNotMatch(serviceSrc, /¿Sacás turnos para tus hijos\?/);
  assert.match(serviceSrc, /wz-hijo-no[\s\S]{0,50}addEventListener[\s\S]{0,50}onDone\(null\)/);
  assert.match(serviceSrc, /T\("service\.dependent\.ask_title", null, "¿El turno es para otra persona\?"\)/);
  assert.match(serviceSrc, /T\("service\.dependent\.ask_sub", null, "Agregala una vez y la próxima vez el turno sale directo, sin volver a cargar sus datos\."\)/);
  // la entrada tras crear la cuenta y la del router siguen llegando
  assert.match(serviceSrc, /if \(viaAuth && !pediatrico && !deps\.length\) \{ stepOfrecerHijo\(\); return; \}/);
  assert.match(serviceSrc, /case "ofrecer-hijo": stepOfrecerHijo\(\); break;/);
});

test('stepAgregarPaciente ahora acepta un parámetro customLede opcional', () => {
  assert.match(serviceSrc, /function stepAgregarPaciente\(onDone, customLede, salida\)/);
  assert.match(serviceSrc, /lede: customLede \|\| T\("service\.who\.add_lede", null, "Agregalo una vez para pedir turnos a su nombre\."\),/);
});

test('el mensaje especial para pediatría usa la key service.who.pediatric_lede', () => {
  // names the service the person chose, not always «Pediatría» (usability round 3, J42)
  assert.match(serviceSrc, /T\("service\.who\.pediatric_lede", \{ servicio: servicioNombre\(\) \}, "\{servicio\} atiende a menores: agregalo para pedir el turno\."\)/);
});

// Runs the real pacienteElegido / stepOfrecerHijo / edadNoAtiende out of
// service.mjs against a stub wizard.
function wizardStep({ apto }) {
  const start = serviceSrc.indexOf('function pacienteElegido(');
  const end = serviceSrc.indexOf('/* =================== PASO 4 · Confirmá');
  assert.ok(start > 0 && end > start);
  const s = {
    host: { innerHTML: '' }, wiz: { usuario: { nombre: 'Ana', apellido: 'Titular' }, paciente: null },
    servicio: { nombre: 'Geriatría' }, buttons: {}, confirmed: 0, agregar: null, titles: [],
  };
  const env = {
    host: s.host, wiz: s.wiz, servicio: s.servicio,
    ensureStep() {}, setStep() {}, widenHost() {}, stepHeader: () => '',
    setTitle: (t) => s.titles.push(t), setSub() {},
    T: (k, vars, fb) => String(fb).replace(/\{(\w+)\}/g, (m, n) => (vars && n in vars ? vars[n] : m)),
    esc: (x) => String(x).replace(/</g, '&lt;'),
    servicioNombre: () => s.servicio.nombre,
    personName: (u) => [u.nombre, u.apellido].filter(Boolean).join(' '),
    $: (sel) => {
      const id = sel.replace('#', '');
      s.buttons[id] = { addEventListener: (type, fn) => { s.buttons[id].click = fn; } };
      return s.buttons[id];
    },
    stepAgregarPaciente: (fn) => { s.agregar = fn; },
    stepConfirm: () => { s.confirmed++; },
    Dependents: { aptosPorEdad: (deps) => (apto ? deps : []) },
  };
  const names = Object.keys(env);
  // eslint-disable-next-line no-new-func
  const fns = new Function(...names, serviceSrc.slice(start, end) + '; return { stepOfrecerHijo, pacienteElegido };')(...names.map((n) => env[n]));
  return { s, ...fns };
}

test('revisión ronda 23: una persona que el servicio no atiende por edad no hace que el turno salga a nombre del titular', () => {
  const { s, stepOfrecerHijo } = wizardStep({ apto: false });
  stepOfrecerHijo();
  s.buttons['wz-hijo-si'].click();
  s.agregar({ nombre: 'Tomi', apellido: 'Hijo', nacimiento: '2024-01-01' });
  assert.equal(s.confirmed, 0, 'no Confirmá behind her back');
  assert.equal(s.wiz.paciente, null, 'nor the holder silently');
  // the question comes back with one sentence and its two ways forward
  assert.match(s.host.innerHTML, /role="status">Geriatría no atiende a Tomi Hijo por su edad\.<\/p>/);
  assert.match(s.host.innerHTML, /id="wz-hijo-si"/);
  assert.match(s.host.innerHTML, /id="wz-hijo-no"/);
  // «No, es para mí» is then the holder's explicit choice
  s.buttons['wz-hijo-no'].click();
  assert.equal(s.wiz.paciente, s.wiz.usuario);
  assert.equal(s.confirmed, 1);
});

test('una persona que el servicio atiende es para quien sale el turno', () => {
  const { s, stepOfrecerHijo } = wizardStep({ apto: true });
  stepOfrecerHijo();
  s.buttons['wz-hijo-si'].click();
  const dep = { nombre: 'Rosa', apellido: 'Madre' };
  s.agregar(dep);
  assert.equal(s.wiz.paciente, dep);
  assert.equal(s.confirmed, 1);
  assert.doesNotMatch(s.host.innerHTML, /wz-hijo-edad/);
});

// usability round 25, J4: on a children-only service the sign-up step says
// whose details it asks for, in its own heading line.
const authSubSrc = (() => {
  const start = serviceSrc.indexOf('function authSub(');
  const end = serviceSrc.indexOf('function mountAuth(');
  assert.ok(start > 0 && end > start, 'authSub sits right before mountAuth');
  return serviceSrc.slice(start, end);
})();
function authSub(servicio, SD) {
  // eslint-disable-next-line no-new-func
  return new Function('servicio', 'T', 'SD', authSubSrc + '; return authSub(SD);')(
    servicio, (k, vars, fb) => k + '|' + fb, SD);
}
const SUB_MINOR = 'Ingresá con tus datos. Si el turno es para un menor, los suyos van después.';

test('ronda 25 J4: en un servicio solo de menores el paso de la cuenta dice de quién son los datos', async () => {
  const SD = await import('../static/platform/dependents.mjs');
  assert.equal(authSub({ edad: { max: 14 } }, SD), 'service.auth.sub_minor|' + SUB_MINOR);
  for (const servicio of [{}, { edad: {} }, { edad: { min: 18 } }, { edad: { max: 18 } }, { edad: { max: 120 } }]) {
    assert.equal(authSub(servicio, SD), 'service.auth.sub|Ingresá para autorizar el turno con tu identidad.');
  }
  assert.equal(readJson('locales/es/service.json')['service.auth.sub_minor'], SUB_MINOR);
  assert.equal(readJson('locales/en/service.json')['service.auth.sub_minor'],
    'Sign in with your own details. If the appointment is for a child, theirs come next.');
});

test('la regla de «servicio de menores» del paso de la cuenta es la de dependents.mjs, no una copia', async () => {
  const SD = await import('../static/platform/dependents.mjs');
  // the step asks the module; it reads no age limit of its own
  assert.doesNotMatch(authSubSrc.replace(/\/\/[^\n]*/g, ''), /edad|max|18/);
  const llamadas = [];
  const espia = { esPediatrico: (s) => { llamadas.push(s); return SD.esPediatrico(s); } };
  const servicio = { edad: { max: 17 } };
  authSub(servicio, espia);
  assert.deepEqual(llamadas, [servicio]);
  // without the module (its import failed) the plain line, never a guess
  assert.equal(authSub(servicio, null), 'service.auth.sub|Ingresá para autorizar el turno con tu identidad.');
  // the step brings the module and writes the line with it
  // (round 51, J6: the line may open with the order's receipt, conOrdenRecibida)
  assert.match(serviceSrc, /loadDependents\(\)\.then\(function \(SD\) \{ if \(currentStep === "auth"\) setSub\(conOrdenRecibida\(authSub\(SD\)\)\); \}/);
});

test('quien tiene 16 y pide para sí en un servicio de adolescentes no lee «tus datos de adulto»', async () => {
  const SD = await import('../static/platform/dependents.mjs');
  const servicio = { edad: { min: 10, max: 17 } };
  const titular = { nacimiento: '2010-01-01' };
  // plan() gives her the turno herself...
  assert.equal(SD.plan([], servicio, titular, new Date(2026, 5, 1)).paciente, titular);
  // ...so the line of that step never tells her to be an adult
  for (const lang of ['es', 'en']) {
    assert.doesNotMatch(readJson('locales/' + lang + '/service.json')['service.auth.sub_minor'], /adult/i);
  }
  assert.doesNotMatch(authSub(servicio, SD), /adult/i);
});

test('la frase de edad está en castellano e inglés a mano', () => {
  assert.equal(readJson('locales/es/service.json')['service.dependent.age_out'], '{servicio} no atiende a {name} por su edad.');
  assert.match(readJson('locales/en/service.json')['service.dependent.age_out'], /\{servicio\}[\s\S]*\{name\}/);
  for (const lang of ['es', 'en']) {
    const cat = readJson(`locales/${lang}/service.json`);
    assert.equal('service.dependent.add_child' in cat, false);
    assert.equal('service.common.not_now' in cat, false);
  }
});
