import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const src = fs.readFileSync(new URL("../static/platform/admin-settings.mjs", import.meta.url), "utf8");
const template = fs.readFileSync(new URL("../templates/admin/settings.html", import.meta.url), "utf8");

test("settings separates general, connectors, and integrations", () => {
  assert.match(src, /function applyDirectState\(replace\) \{[\s\S]*?var requested = parseDirectState\(\);[\s\S]*?VISTA = owner \|\| requested\.view;/);
  assert.match(src, /VISTA === "connectors"\s*\?\s*renderConnectors\(\)/);
  // The tab row names the section; the screen title stays «Ajustes» (D6).
  assert.match(template, /data-settings-view="connectors">\{\{ t\('admin\.system\.settings\.nav\.connectors'/);
  assert.match(src, /data-connector-hsi/);
  assert.match(src, /grupo: "connectors", valores: \{ HSI_ENABLED: enabled \}/);
  assert.match(template, /static\('platform\/admin-settings\.mjs'\)/);
});

test("seguridad reuses the same card/row pattern as the other groups", () => {
  assert.match(src, /data-grupo="seguridad"/);
  assert.match(src, /row\("IPS_EXENTAS"/);
});

// Admin review 2026-11-08 (D5): Datos e idiomas had six filled «Guardar», one
// per section. One button at the end of the screen, in the page flow (no
// sticky save bars, ui-rules), saves them all.
test("Datos e idiomas has one «Guardar» and no per-section save", () => {
  assert.equal((src.match(/data-guardar-todo>/g) || []).length, 1);
  assert.match(src, /\.set-savebar\{display:flex;/);
  assert.doesNotMatch(src, /\.set-savebar\{[^}]*position:sticky/);
  assert.match(src, /renderSeguridad\(\) \+ renderGuardar\(\)/);
  // The only per-card «Guardar» left is the integrations' one (with «Probar»).
  assert.equal((src.match(/class="btn btn-accent set-guardar"/g) || []).length, 1);
  assert.match(src, /set-guardar" ' \+\s*'data-grupo="api_keys"/);
  assert.doesNotMatch(src, /data-feriados-guardar/);
  assert.match(src, /var GRUPOS_GENERALES = \["location", "languages", "chat", "turnos", "feriados", "seguridad"\];/);
});

test("Conectores names the HSI state in the same words as Sistema", () => {
  // One reading for the three places (the server sends it translated); the
  // card tolerates a payload without it.
  assert.match(src, /function hsiStateHtml\(estado\)/);
  assert.match(src, /hsiStateHtml\(\(data\.connectors \|\| \{\}\)\.hsi\)/);
  assert.match(src, /estado\.modo_texto \|\| ""/);
  // Server mode: the journal line names the parts that exist, never the zeros,
  // and «hace 5 minutos» comes from the one shared formatter — the one that
  // reads an old instant on the installation's clock, never the reader's.
  assert.match(src, /Dates\.instanteServidor\(diario\.ultima\)/);
  assert.doesNotMatch(src, /Dates\.relativo\(diario/);
  // A transmission that happened is never «none»: without the formatter (or
  // when its optional import fails) the line prints the server's own text.
  assert.match(src, /String\(diario\.ultima\)\.slice\(0, 16\)\.replace\("T", " "\)/);
  assert.match(src, /then\(function \(m\) \{ Dates = m; \}, function \(\) \{ Dates = null; \}\)/);
  assert.match(src, /Number\(diario\.en_cola\) > 0/);
  assert.match(src, /Number\(diario\.errores\) > 0/);
  assert.match(src, /partes\.join\(", "\)/);
  assert.match(src, /admin\.system\.settings\.connectors\.hsi_none_yet/);
  // Centers: one per row through the panel's one list (hsi-sync.mjs, also
  // /admin/hsi and Estado), never a comma-separated summary.
  assert.match(src, /HsiSync\.centrosHtml\(estado\.centros, \{ marcar: estado\.modo === "extension" \}\)/);
  assert.doesNotMatch(src, /estado\.centros_texto|estado\.centros_detalle/);
  // The on/off settings are the panel's switch, the sentence is not glued to a bold mode.
  assert.match(src, /switchHtml\('name="HSI_ENABLED" data-connector-hsi'/);
  assert.match(src, /<span class="hor-switch"><input type="checkbox" role="switch" /);
  assert.doesNotMatch(src, /set-toggle|<p class="set-hsi"><b>/);
});

test("language choices use full names", () => {
  assert.match(src, /es: "Español"/);
  assert.match(src, /en: "English"/);
  assert.match(src, /languageName\(code\)/);
  assert.doesNotMatch(src, /esc\(code\.toUpperCase\(\)\)/);
});

test("AI chat greeting is editable per available language", () => {
  assert.match(src, /function renderChat\(\)/);
  assert.match(src, /data-grupo="chat"/);
  assert.match(src, /textarea data-key=/);
  assert.match(src, /\{brand\}/);
});

test("AI inference keeps the cloud endpoint fixed and exposes profiles clearly", () => {
  assert.match(src, /function inferenceProfile\(\)/);
  assert.match(src, /"cloud_shared", "hosted_jurisdiction", "self_hosted_vllm"/);
  assert.match(src, /data-inference-profile/);
  assert.match(src, /data-inference-base/);
  assert.match(src, /base\.disabled = select\.value === "cloud_shared"/);
  assert.match(src, /profile_cloud_shared/);
  assert.match(src, /profile_hosted_jurisdiction/);
  assert.match(src, /profile_self_hosted/);
});

test("saving one integration preserves unsaved sibling-card inputs", () => {
  assert.match(src, /function refreshIntegrationCard\(sec, cardId\)/);
  assert.match(src, /oldCard\.replaceWith\(freshCard\)/);
  assert.match(src, /refreshIntegrationCard\(sec, card\.getAttribute\("data-integracion-card"\)\)/);
  assert.doesNotMatch(src, /if \(grupo === "api_keys"\) render\(\)/);
});

test("settings form fits narrow containers and adds no row dividers", () => {
  assert.match(src, /\.set-field\{[^}]*min-width:0/);
  assert.match(src, /\.set-field input:not\(\[type=checkbox\]\):not\(\[type=radio\]\),\.set-field select,\.set-field textarea\{[^}]*font-size:16px[^}]*min-height:40px/);
  // Checkboxes/radios carry the readable form scale too: their computed
  // font-size must never fall back to the 13.33px UA default (the
  // admin-screen e2e floors every #sec-settings control at 16px).
  assert.match(src, /\.set-field input\[type=checkbox\],\.set-field input\[type=radio\]\{[^}]*font-size:20px/);
  assert.match(src, /\.set-actions \.btn\{min-height:var\(--adm-btn-h,36px\);[^}]*font-size:var\(--adm-btn-font,14px\)/);
  // En pantalla táctil, el área de toque. La cadena de paquetes ya no es un
  // multi-select con instrucción de teclado («Ctrl/Cmd+click»): son casillas.
  assert.match(src, /@media\(pointer:coarse\)\{\.set-field input:not\(\[type=checkbox\]\):not\(\[type=radio\]\),\.set-field select,\.set-field textarea,\.set-actions \.btn,\.set-savebar \.btn\{min-height:44px;\}\}/);
  assert.doesNotMatch(src, /set-chain-hint|<select multiple/);
  assert.ok(src.includes('.replace("<select ", \'<select id="set-f-\''));
  assert.doesNotMatch(src, /\.set-row\{[^}]*border-(?:top|bottom)/);
});
