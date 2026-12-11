// Guardas de fuente para la campanita de triage rojo (admin-alerts.js,
// 2026-08-01): no es una sección con hash propio (vive en .adm-h1row en
// TODAS las pantallas), así que estos tests no siguen el patrón de
// admin-section-wiring-guard — cubren el polling liviano, la visibilidad
// por rol, y que wa.me/tel se arman con el módulo Format (nunca un formateador
// nuevo).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const jsPath = join(ROOT, 'static/platform/admin-alerts.mjs');
const read = (name) => readFileSync(join(ROOT, name), 'utf8');

test('native alerts exists, classic source is retired and the shared shell imports it', () => {
  assert.ok(existsSync(jsPath));
  assert.equal(existsSync(join(ROOT, 'admin-alerts.js')), false);
  const base = read('templates/admin/base.html');
  assert.match(base, /static\('platform\/admin-alerts\.mjs'\)/);
});

test('the direct shell exclusively owns the bell with its server-verified role', () => {
  const base = read('templates/admin/base.html');
  assert.match(base, /const role = \{\{ screen_rol\(\)\|tojson \}\}/);
  assert.match(base, /mod\.mountAlerts\(\{\s*root: document, role\s*\}\)/);
  const app = read('static/root/admin-app.js');
  assert.doesNotMatch(base + app, /sanaInitAlerts/);
});

test('bell is scoped to admin + medico only, and tears itself down otherwise', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /export function mountAlerts\(options\)/);
  assert.match(js, /role !== "admin" && role !== "medico"/);
  assert.match(js, /clearInterval\(pollTimer\)/);
});

test('polls the cheap count endpoint every ~60s, not the full list', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /POLL_MS = 60000/);
  assert.match(js, /setInterval\(poll, POLL_MS\)/);
  const pollFn = /function poll\(\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(pollFn, 'poll debe existir');
  assert.match(pollFn[0], /\/api\/admin\/intake\/alerts\/count/);
  assert.doesNotMatch(pollFn[0], /\/api\/admin\/intake\/alerts["']\)/, 'el poll no debe pedir la lista completa');
});

test('the full list is fetched only when the panel opens', () => {
  const js = readFileSync(jsPath, 'utf8');
  const abrir = /function abrirPanel\(\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(abrir, 'abrirPanel debe existir');
  assert.match(abrir[0], /cargarLista\(\)/);
  const cargarLista = /function cargarLista\(\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(cargarLista, 'cargarLista debe existir');
  assert.match(cargarLista[0], /api\("\/api\/admin\/intake\/alerts"\)/);
});

test('a row is who, what and when: «Name, age», the marked summary, the quiet time — no chip, doctor, service or buttons', () => {
  const js = readFileSync(jsPath, 'utf8');
  const fila = /function filaHtml\(a\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(fila, 'filaHtml debe existir');
  // the canonical formatters, never a new one
  assert.match(js, /importStatic\("platform\/format\.mjs"\)/);
  assert.match(fila[0], /Format\.nombre\(a\.paciente\)/);
  assert.match(fila[0], /Format\.edad\(a\.nacimiento\)/);
  assert.match(fila[0], /cuandoCorto\(a\.fecha\)/);
  assert.doesNotMatch(js, /SanaFormat/);
  // a person without a name is named by the localized ID label, not «Dni»
  assert.match(fila[0], /T\("admin\.system\.alerts\.dni", \{ dni: a\.dni \}, "DNI \{dni\}"\)/);
  // the summary with its key phrases
  assert.match(fila[0], /resumenMarcado\(a\.resumen, a\.resumen_claves\)/);
  // the menu is red triage by its name; the doctor reading it is the doctor named
  assert.doesNotMatch(fila[0], /queue-triage|a\.medico|a\.servicio|wa\.me|tel:|alert-row-actions/);
  assert.doesNotMatch(js, /alert-bell-title|Unseen red triage/);
});

test('each row links to the doctor-facing consulta view and can be marked seen', () => {
  const js = readFileSync(jsPath, 'utf8');
  // Desde una pantalla directa (/admin/<screen>) el href vuelve a /admin
  // primero — el prefijo se decide por window.SANA_ADMIN_SCREEN, no por
  // dos implementaciones. El comportamiento ejecutable (los DOS hrefs
  // reales que produce) está en tests/admin-shell-shared.test.mjs.
  assert.match(js, /"\/admin\/consult\?interview=" \+ encodeURIComponent\(a\.id\)/);
  assert.match(js, /href="' \+ consultaHref/);
  assert.match(js, /data-ack="' \+ esc\(a\.id\)/);
  // the whole row is the link; the × after it marks seen, named for a screen reader
  assert.match(js, /'<a class="alert-row-link" href="' \+ consultaHref \+ '">'/);
  assert.match(js, /class="alert-row-ack hr-x" data-ack="' \+ esc\(a\.id\) \+ '" aria-label="' \+ esc\(visto\) \+ '" title="' \+ esc\(visto\) \+ '"><\/button>/);
});

test('ack posts to the alerts ack endpoint and refreshes the badge', () => {
  const js = readFileSync(jsPath, 'utf8');
  const ackWire = /function onAckClick\(e\) \{[\s\S]*?\n  \}/.exec(js);
  assert.ok(ackWire, 'el wiring de [data-ack] debe existir');
  assert.match(ackWire[0], /\/api\/admin\/intake\/alerts\/" \+ encodeURIComponent\(id\) \+ "\/ack/);
  assert.match(ackWire[0], /method: "POST"/);
  assert.match(ackWire[0], /poll\(\)/);
});



test('the alert control never exposes an icon-font token as visible fallback text', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.doesNotMatch(js, />notifications</);
  assert.match(js, /label\.className = "alert-bell-label"/);
  assert.match(js, /label\.textContent = T\("admin\.system\.alerts\.label", null, "Triage rojo"\)/);
});

test('a row says when with a quiet relative time, never the whole date within two days', () => {
  const js = readFileSync(jsPath, 'utf8');
  assert.match(js, /if \(h >= 6 && h < 48\) return Tn\("date\.hours_ago", h, \{ h: h \}, "hace \{n\} hora", "hace \{h\} horas"\);/);
  assert.match(js, /var cuando = cuandoCorto\(a\.fecha\);/);
});

test('the Red triage menu writes every notification whole: no clamp, room for 2-4 lines', () => {
  // 2026-11-30, the product owner: «plenty of room to write the notification whole»
  const js = readFileSync(jsPath, 'utf8');
  const sum = js.match(/\.alert-row-sum\{[^}]*\}/)[0];
  assert.doesNotMatch(sum, /line-clamp|overflow:hidden|text-overflow/);
  assert.match(js, /\.alert-bell-panel\{[^}]*width:min\(560px,90vw\);max-height:70vh;overflow:auto;/);
});
