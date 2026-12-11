/* «Hay turno con <médico> …» del listado abre la reserva con esa persona
   (responsable del producto, 2026-11-19): el título y la pestaña dicen
   «Turno con <médico>», y la tarjeta del turno lleva su foto al centro en vez
   de repetir el nombre. Sin foto no se dibuja cara (nunca un círculo de
   iniciales). */
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import * as Cards from '../static/platform/appointment-card.mjs';

const src = fs.readFileSync(new URL('../app/modules/turnos/service.mjs', import.meta.url), 'utf8');
const es = JSON.parse(fs.readFileSync(new URL('../locales/es/page.json', import.meta.url), 'utf8'));
const en = JSON.parse(fs.readFileSync(new URL('../locales/en/page.json', import.meta.url), 'utf8'));

test('el título «Turno con» sale sólo con médico y horario elegidos, en Confirmá y en la cuenta', () => {
  assert.match(src, /function turnoConTitulo\(key\) \{\s*if \(\(key !== "cuenta" && key !== "confirm"\) \|\| !wiz\.slotMedico \|\| !wiz\.slotCuando\) return "";/);
  assert.match(src, /T\("page\.wizard\.turno_con", \{ nombre: wiz\.slotMedico \}, "Turno con " \+ wiz\.slotMedico\)/);
  // la pestaña acompaña al título y vuelve al general cuando no hay médico
  assert.match(src, /var conMedico = turnoConTitulo\(key\);\s*setTitle\(conMedico \|\| STEP_TITLE\[key\] \|\| title\);\s*setTab\(conMedico\);/);
  assert.match(src, /function setTab\(head\) \{\s*if \(TAB_TAIL && \(head \|\| data\.titulo\)\) document\.title = \(head \|\| data\.titulo\) \+ TAB_TAIL;\s*\}/);
});

test('el médico del título es el del horario elegido, y sin horario no hay médico', () => {
  // la cola de la pestaña viene del server, no se recorta del título
  assert.match(src, /var TAB_TAIL = data\.tab_tail \|\| "";/);
  // elegir otra hora pone en la URL al médico de ESA hora (recarga, vuelta del SSO)
  assert.match(src, /recordarSlotEnUrl\(dia, hora\);\s*(\/\/[^\n]*\n\s*)*ponerEnUrl\("medico", medicoId \|\| null\);/);
  // «Contanos tu caso» sin horario: el título vuelve a ser el general
  assert.match(src, /"Cualquier horario"\)( \+ \(plazo \? " · " \+ plazo : ""\))?;\s*(\/\/[^\n]*\n\s*)*wiz\.slotMedico = null; wiz\.slotMedicoId = null; wiz\.slotCuando = null;\s*afterHorario\(\);/);
});

test('la tarjeta del turno pone la foto del médico y no repite su nombre', () => {
  const card = src.slice(src.indexOf('function turnoCardHtml'), src.indexOf('function turnoCardHtml') + 5200);
  assert.match(card, /var conH1 = !!turnoConTitulo\("confirm"\);/);
  // la tarjeta compartida: con el médico en el H1 queda la foto, se va el nombre
  assert.match(card, /doctorNamed: conH1/);
  const fila = src.slice(src.indexOf('function turnoFila'), src.indexOf('function turnoCardHtml'));
  assert.match(fila, /medico_foto_style: \(wiz\.slotMedicoId && MEDICO_FOTO\[wiz\.slotMedicoId\]\) \|\| ""/);
  const foto = 'background-image:url(\'/static/medicos.webp\');background-position:0 -64px;';
  const draw = (it, opts) => Cards.create({ esc: String, center: () => ({}) }).cardHtml(
    { servicio_id: 'cardio', medico_asignado: 'Dra. Uno', turno_dt: '2031-03-04T09:00', ...it }, { state: 'draft', ...opts });
  const conFoto = draw({ medico_foto_style: foto }, { doctorNamed: true });
  assert.match(conFoto, /class="pt-av pt-av-sprite"/);
  assert.doesNotMatch(conFoto, /Dra\. Uno/);
  // sin foto: ningún marcador de iniciales, ni en el asistente ni en la tarjeta
  assert.doesNotMatch(src, /wz-medico-iniciales|initials/);
  assert.doesNotMatch(draw({}, { doctorNamed: true }), /pt-av-init|>DU</);
});

test('el catálogo trae la frase entera en los dos idiomas a mano', () => {
  assert.equal(es['page.wizard.turno_con'], 'Turno con {nombre}');
  assert.equal(en['page.wizard.turno_con'], 'Appointment with {nombre}');
});
