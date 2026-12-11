// Lector de código de barras del DNI (pistola USB en modo teclado): el payload
// tal como llega a Windows con cada combinación de teclados. Datos sintéticos.
import test from 'node:test';
import assert from 'node:assert/strict';

import { escucharLectorEnFormulario, juntarLeido, pareceBarcode, parsePayload } from '../static/platform/dni-scan.mjs';

// DNI nuevo (tarjeta 2012 en adelante): trámite@apellido@nombres@sexo@dni@ejemplar@nacimiento@emisión@código
const NUEVO = '00123456789@GOMEZ@MARIA JOSE@F@30123456@B@26/04/1985@12/08/2014@205';
const ESPERADO_NUEVO = { dni: '30123456', apellido: 'GOMEZ', nombres: 'MARIA JOSE', sexo: 'F', nacimiento: '1985-04-26' };
// DNI de tarjeta anterior: empieza con «@», DNI con relleno, ejemplar, nacionalidad y fechas «25 FEB 1970»
const VIEJO = '@21458962    @A@PEREZ@JUAN CARLOS@ARGENTINA@25 FEB 1970@M@07 JUN 2010@00012345678@1';
const ESPERADO_VIEJO = { dni: '21458962', apellido: 'PEREZ', nombres: 'JUAN CARLOS', sexo: 'M', nacimiento: '1970-02-25' };

// Lo que le pasa al texto cuando la pistola está configurada con el teclado de
// EE.UU. y Windows tiene el español (España o Latinoamérica): Shift+2 «@» es
// la comilla doble y la tecla de la barra «/» es el guion.
const wedgeEspanol = (s) => s.replace(/@/g, '"').replace(/\//g, '-');

test('DNI nuevo con la distribución correcta', () => {
  assert.equal(pareceBarcode(NUEVO), true);
  assert.deepEqual(parsePayload(NUEVO), ESPERADO_NUEVO);
});

test('DNI nuevo: Windows en español con la pistola en EE.UU. (arroba → comillas, barra → guion)', () => {
  const crudo = wedgeEspanol(NUEVO);
  assert.equal(pareceBarcode(crudo), true);
  assert.deepEqual(parsePayload(crudo), ESPERADO_NUEVO);
});

test('DNI de tarjeta anterior, con arrobas y con comillas', () => {
  assert.equal(pareceBarcode(VIEJO), true);
  assert.deepEqual(parsePayload(VIEJO), ESPERADO_VIEJO);
  const crudo = wedgeEspanol(VIEJO);
  assert.equal(pareceBarcode(crudo), true);
  assert.deepEqual(parsePayload(crudo), ESPERADO_VIEJO);
});

test('DNI de tarjeta anterior con los campos entre comillas', () => {
  const entre = '"@"21458962"@"A"@"PEREZ"@"JUAN CARLOS"@"ARGENTINA"@"25 FEB 1970"@"M"@"07 JUN 2010"';
  assert.deepEqual(parsePayload(entre), ESPERADO_VIEJO);
  // y con las arrobas vueltas comillas: tres seguidas entre campo y campo
  assert.deepEqual(parsePayload(entre.replace(/@/g, '"')), ESPERADO_VIEJO);
});

test('la Ñ del apellido: «;» y «:» de la tecla de EE.UU., y la ñ directa', () => {
  const con = (ap) => NUEVO.replace('GOMEZ', ap);
  assert.equal(parsePayload(con('NU:EZ')).apellido, 'NUÑEZ');
  assert.equal(parsePayload(con('NU;EZ')).apellido, 'NUÑEZ');
  assert.equal(parsePayload(con('NUÑEZ')).apellido, 'NUÑEZ');
  assert.equal(parsePayload(con('nuñez')).apellido, 'NUÑEZ');
  assert.equal(parsePayload(wedgeEspanol(con('PE:A'))).apellido, 'PEÑA');
});

test('mayúsculas invertidas (Bloq Mayús) y acentos no cambian lo leído', () => {
  const invertido = NUEVO.replace('GOMEZ', 'gomez').replace('MARIA JOSE', 'maria jose').replace('@F@', '@f@');
  assert.deepEqual(parsePayload(invertido), ESPERADO_NUEVO);
  assert.equal(parsePayload(VIEJO.replace('FEB', 'feb').replace('JUN', 'Jun')).nacimiento, '1970-02-25');
  assert.equal(parsePayload(VIEJO.replace('FEB', 'ENE')).nacimiento, '1970-01-25');
});

test('el ejemplar M, F o X pegado al DNI no se toma por el sexo', () => {
  assert.equal(parsePayload(NUEVO.replace('@B@', '@M@')).sexo, 'F');
  assert.equal(parsePayload(NUEVO.replace('@F@30123456@B@', '@M@30123456@F@')).sexo, 'M');
});

test('un código que no es un DNI no se toma por uno', () => {
  assert.equal(parsePayload('7790001234567'), null);
  assert.equal(parsePayload('https://www.example.com/a@b@c@d'), null);
  assert.equal(pareceBarcode('7790001234567'), false);
  assert.equal(parsePayload(''), null);
  assert.equal(parsePayload(NUEVO.replace('@F@', '@')), null);
});

test('ruido del lector: prefijo, sufijo y espacios en los extremos', () => {
  assert.deepEqual(parsePayload('\x02' + NUEVO + '\r\n'), ESPERADO_NUEVO);
  assert.deepEqual(parsePayload('  ' + NUEVO + '  '), ESPERADO_NUEVO);
});

// --- el lector de formulario con una ráfaga de teclas a velocidad de pistola ---
function relojFalso() {
  const pendientes = new Map();
  let n = 0;
  return {
    esperar(fn) { pendientes.set(++n, fn); return n; },
    cancelar(id) { pendientes.delete(id); },
    correr() { const fns = [...pendientes.values()]; pendientes.clear(); fns.forEach((fn) => fn()); },
  };
}
function fakeRoot() {
  const listeners = new Map();
  return {
    listeners,
    addEventListener(type, fn) { listeners.set(type, fn); },
    removeEventListener(type, fn) { if (listeners.get(type) === fn) listeners.delete(type); },
  };
}

test('el espacio del nombre no acciona un botón con el foco mientras entra la ráfaga', () => {
  const root = fakeRoot();
  const boton = { value: '' };
  const leidos = [];
  let t = 0;
  escucharLectorEnFormulario(root, (p) => leidos.push(p), Object.assign({ ahora: () => (t += 3) }, relojFalso()));
  const frenadas = [];
  for (const ch of wedgeEspanol(NUEVO)) {
    root.listeners.get('keydown')({ key: ch, target: boton, preventDefault() { frenadas.push(ch); } });
  }
  assert.ok(frenadas.includes(' '), 'el espacio de la ráfaga se frena');
  root.listeners.get('keydown')({ key: 'Enter', target: boton, preventDefault() {} });
  assert.deepEqual(leidos, [ESPERADO_NUEVO]);
});

test('una persona escribiendo un nombre con espacios no pierde los espacios', () => {
  const root = fakeRoot();
  const campo = { value: '' };
  let t = 0;
  escucharLectorEnFormulario(root, () => {}, Object.assign({ ahora: () => (t += 90) }, relojFalso()));
  const frenadas = [];
  for (const ch of 'ana maria de la fuente') {
    root.listeners.get('keydown')({ key: ch, target: campo, preventDefault() { frenadas.push(ch); } });
  }
  assert.deepEqual(frenadas, []);
});

test('juntarLeido: otro documento no se mezcla con el anterior; el mismo se completa', () => {
  const A = { dni: '30123456', apellido: 'GOMEZ', nombres: 'MARIA', sexo: 'F', nacimiento: '1985-04-26' };
  const B = { dni: '21458962', apellido: 'PEREZ', nombres: '', sexo: '', nacimiento: '' };
  assert.deepEqual(juntarLeido(A, B, false), B);
  const mismo = { dni: '30.123.456', apellido: '', nombres: '', sexo: '', nacimiento: '' };
  assert.equal(juntarLeido(A, mismo, false).apellido, 'GOMEZ');
});

test('el sexo pegado al DNI, sin otro campo de sexo, se lee como sexo y no como ejemplar', () => {
  const r = parsePayload('00123456789@GOMEZ@MARIA JOSE@30123456@F@26/04/1985@12/08/2014@205');
  assert.equal(r && r.sexo, 'F');
});
