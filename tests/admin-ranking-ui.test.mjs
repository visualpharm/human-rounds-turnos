// Guardas de fuente para el ranking de asistencia en el panel (2026-07-27).
// Mismo patrón que admin-cola.test.mjs: node --test sobre el texto de los
// archivos. Lo que se clava acá son decisiones que ya se discutieron una vez y
// que un refactor descuidado desharía sin que nada más se queje.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const pac = readFileSync(join(ROOT, 'static/platform/admin-patients.mjs'), 'utf8');
const cola = readFileSync(join(ROOT, 'static/platform/admin-queue.mjs'), 'utf8');
const app = readFileSync(join(ROOT, 'static', 'root', 'admin-app.js'), 'utf8');

test('la lista de pacientes tiene columna de asistencia y se puede ordenar por ella', () => {
  // Un ranking que no se puede ordenar no es un ranking.
  assert.match(pac, /key:\s*"ranking",\s*label:\s*T\("admin\.queue\.patients\.col\.attendance",\s*null,\s*"Asistencia"\)/);
  // La cabecera (data-sort, aria-sort) es la única del panel.
  assert.match(pac, /Filters\.headHtml\(activas, ORDEN\)/);
  assert.match(pac, /Filters\.sortKeyOf\(e\)/);
});

test('ordenar también funciona con teclado', () => {
  // La mesa de admisión incluye a una persona que usa lector de pantalla:
  // ordenar sólo con el mouse la deja afuera de la columna.
  // Enter y Espacio los decide la cabecera única (Filters.sortKeyOf).
  assert.match(pac, /keydown/);
  assert.match(pac, /ordenarPor\(Filters\.sortKeyOf\(e\)\)/);
});

test('sin historial no se muestra número', () => {
  // El puntaje de quien no tiene historia es el promedio del hospital. Verlo
  // repetido en veinte filas se lee como veinte notas puestas a gente que
  // todavía no hizo nada.
  // Ahora la asistencia son las tres barras del panel sin número en la celda:
  // sin historia no hay nivel (Forecast.level) y el globo lo dice con palabras.
  assert.ok(!/pat-rank-n/.test(pac), 'la celda ya no escribe el porcentaje');
  // Y sin nivel no se dibuja nada (2026-11-05): tres barras vacías en
  // la mitad de las filas eran un «nada» repetido.
  assert.match(pac, /if \(!Forecast\.level\(r\)\) return "";\n\s*return Forecast\.barsHtml\(r, T, \{ cls: "pat-bars", title: rankTitulo\(r\), none: "" \}\);/);
  assert.match(pac, /if \(r\.sin_historial\) return T\("admin\.queue\.patients\.no_attendance_history"/);
});

test('los motivos se listan uno por línea, nunca pegados con puntos medios', () => {
  // ui-rules: una lista son bullets de a uno, jamás 2+ ítems unidos por " · ".
  assert.ok(!/motivos[^\n]*join\(" · "\)/.test(pac), 'motivos no se unen con punto medio');
  assert.ok(!/motivos\|\|\[\]\)\.join\(' · '\)/.test(app), 'idem en el diálogo de asistencia');
  assert.match(app, /attendance-dialog-porque/);
});

test('la ficha aclara que el puntaje no bloquea nada', () => {
  // Sin esa línea un puntaje bajo se lee como una sanción, y no lo es: el
  // bloqueo del canal web es otra regla, con su propio umbral.
  assert.match(pac, /no bloquea nada/);
});

test('el ranking se calcula en el server, no en el cliente', () => {
  // Un cliente que recalcule el puntaje se desincroniza del mail y del resto
  // del panel. El cliente sólo pinta lo que vino.
  assert.ok(!/Math\.pow\(0\.5/.test(pac), 'el decaimiento no se recalcula en JS');
  assert.ok(!/PRIOR/.test(pac), 'el prior no vive en el cliente');
});

test('Pacientes de hoy: las barras del historial tienen su columna; Atendió / No vino siguen en la ficha', () => {
  // Product owner, 2026-10-26: «show the prognosis as the bars»; 2026-11-09:
  // Atendió / No vino only in the card; 2026-11-28: the bars in a column of
  // their own («his attendance rating»), never a choice in the gear.
  assert.doesNotMatch(cola, /key:\s*"historial"/);
  assert.match(cola, /\{ key: "asistencia", [^}]*fija: true \}/);
  const celda = /function barrasCellHtml\(t\) \{[\s\S]*?\n  \}/.exec(cola);
  assert.ok(celda, 'barrasCellHtml existe');
  // 2026-11-29: the column exists only without the arrival column; with the
  // arrival, the bars live in its cell (llegadaCellHtml), whose export keeps the line.
  assert.match(celda[0], /data-export="' \+ esc\(Forecast\.patientLine\(t\.ranking, T\)\)/);
  assert.match(cola, /barras \? Forecast\.patientLine\(t\.ranking, T\) : ""/);
  assert.doesNotMatch(celda[0], /data-valor|botonesHtml|marcadoHtml/);
  assert.doesNotMatch(cola, /pac \+ historialBarrasHtml\(t\)/);
});

test('en la cola el historial se dibuja con barras de la pieza compartida; el número no se pinta', () => {
  // Al lado del nombre de alguien que está por entrar, un "51" se lee como
  // una nota escolar: son las tres barras de attendance-forecast.mjs
  // (nivel + en cuántos turnos se basa como nombre accesible).
  const m = /function historialBarrasHtml\([\s\S]*?\n  \}/.exec(cola);
  assert.ok(m, 'historialBarrasHtml existe');
  assert.match(m[0], /Forecast\.cellHtml\(t\.ranking, T\)/);
  assert.ok(!/puntaje/.test(m[0]), 'el puntaje no se pinta');
});

test('tres bandas en todas las listas: «Suele venir» no se ofrece y un filtro guardado con ella cae en «Viene siempre»', () => {
  const pac = readFileSync(join(ROOT, 'static/platform/admin-patients.mjs'), 'utf8');
  const mis = readFileSync(join(ROOT, 'static/platform/admin-my-appointments.mjs'), 'utf8');
  for (const src of [pac, mis, cola]) assert.doesNotMatch(src, /suele-venir"\s*[:,]|usually_comes/);
  // The filter's choices are the bars' own bands (attendance-forecast.mjs bandOptions).
  assert.match(pac, /BANDAS = Forecast\.bandOptions\(T\)\.map\(/, 'la lista del filtro sale de la pieza compartida');
  const forecast = readFileSync(join(ROOT, 'static/platform/attendance-forecast.mjs'), 'utf8');
  const slugs = [...forecast.matchAll(/slug: "([a-z-]+)"/g)].map(x => x[1]);
  assert.deepEqual(slugs, ['viene-siempre', 'falta-a-veces', 'falta-seguido', 'sin-historial']);
  assert.match(forecast, /return BANDS\.concat\(\[NO_HISTORY\]\)\.map\(/);
  assert.match(pac, /if \(FILTROS\.banda === "suele-venir"\) FILTROS\.banda = "viene-siempre";/);
});
