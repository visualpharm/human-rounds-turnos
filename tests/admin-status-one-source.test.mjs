// tests/admin-status-one-source.test.mjs — one appointment state for the panel
// (2026-11-30, the product owner: «one and the same code for every repeated
// thing in the panel; I don't want to fix each page separately»).
//
// An appointment's state (pendiente, aprobada, rechazada, cancelada, «Cancelado
// en HSI», the marked attendance, the patient's answer to the reminder) is
// worded, coloured and drawn once, by static/platform/format.mjs: ONE wire
// value → catalog key map (ESTADOS), estadoTexto / estadoTono / estadoHtml, and
// ONE look (.adm-status in admin-direct.css). A screen that spells a state's
// catalog key itself, or builds the badge's markup by hand, is a second copy.
// PENDING is a ratchet towards zero: its numbers only go down, a file at zero
// leaves the list, and every line says why it is still there.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("../", import.meta.url);
const read = (rel) => fs.readFileSync(new URL(rel, root), "utf8");
globalThis.SANA_COUNTRY_PHONE = JSON.parse(read("packs/ar/country.json")).phone;

const SOURCE = "static/platform/format.mjs";

// What a hand-made copy looks like: a state's own catalog key, or the badge's class.
const STATE_KEYS = /admin\.content\.catalog\.doctors\.request_status_|admin\.queue\.patient_appts\.(?:approved|rejected|cancelled|pending_short)["']|admin\.queue\.attendance\.(?:presente|ausente)["']|admin\.queue\.solicitudes\.cancelada_celda_hsi|admin\.queue\.solicitudes\.(?:asistio|no_asistio)["']|admin\.queue\.print\.state\./g;
const BADGE = /class=\\?["'][^"'\\]*\badm-status\b/g;

const PENDING = {
  // «Pacientes de hoy»: the Atendió / No vino buttons and the marked line.
  "static/platform/admin-queue.mjs": { n: 4, why: "held by its own open work" },
  // Solicitudes' attendance select and the visit-history dialog say «Asistió /
  // No asistió»: a control's choices and a log of past marks; the same word
  // as the badge there is a copy change of that screen.
  "static/root/admin-app.js": { n: 4, why: "attendance select and visit-history log, worded «Asistió / No asistió»" },
  // The printed agenda copies HSI's own sheet (Atendido / Ausente / Asignado) on purpose.
  "app/modules/turnos/agenda_print.py": { n: 5, why: "the printed agenda speaks the words of HSI's own sheet" },
};

// Every panel file that may draw a state: the panel's modules, the classic
// panel script, the panel templates, the modules' admin screens, and the
// server side that words the printed agenda. The patient site has its own
// request list (account-requests.mjs) and is not scanned.
const PANEL_EXTRA = new Set(["doctor-workspace.mjs", "intake-explainer.mjs", "hsi-sync.mjs", "appointment-card.mjs"]);
function scanned() {
  const out = [];
  for (const name of fs.readdirSync(new URL("static/platform/", root))) {
    if (name.endsWith(".mjs") && (name.startsWith("admin-") || PANEL_EXTRA.has(name))) out.push("static/platform/" + name);
  }
  out.push("static/root/admin-app.js", "app/modules/turnos/agenda_print.py");
  (function walk(dir) {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/");
      else if (entry.name.endsWith(".html")) out.push(dir + entry.name);
    }
  })("templates/admin/");
  (function walk(dir) {
    for (const entry of fs.readdirSync(new URL(dir, root), { withFileTypes: true })) {
      if (entry.isDirectory()) walk(dir + entry.name + "/");
      else if (/^admin[-_].*\.(mjs|html)$/.test(entry.name)) out.push(dir + entry.name);
    }
  })("app/modules/");
  return out;
}

test("no panel file words or draws an appointment state by hand", () => {
  const counts = {};
  for (const rel of scanned()) {
    if (rel === SOURCE) continue;
    const text = read(rel);
    const n = (text.match(STATE_KEYS) || []).length + (text.match(BADGE) || []).length;
    if (n) counts[rel] = n;
  }
  for (const [rel, n] of Object.entries(counts)) {
    assert.ok(rel in PENDING, rel + " words or draws a state by hand (" + n + "): use estadoTexto / estadoHtml of " + SOURCE);
    assert.ok(n <= PENDING[rel].n, rel + ": " + n + " hand-made state copies, the ratchet allows " + PENDING[rel].n);
  }
  for (const [rel, { n: allowed }] of Object.entries(PENDING)) {
    assert.ok(counts[rel], rel + " no longer words a state by hand: delete it from PENDING");
    assert.equal(counts[rel], allowed, rel + ": lower its PENDING number to " + counts[rel]);
  }
});

test("the screens that show a state take it from the one renderer", () => {
  const uses = {
    "static/platform/admin-patients.mjs": /Format\.estadoHtml\(t, \{\s*como: "turno", hsi: true, cls: "pat-appt-st"/,
    "static/platform/admin-my-appointments.mjs": /Format\.estadoHtml\(t, \{ confirmacion: true, estado: false, cls: "mt-estado" \}\)/,
    "static/platform/admin-content.mjs": /Format\.estadoHtml\(s\.estado, \{ cls: "solmod-state" \}\)/,
    "static/platform/admin-animals.mjs": /Format\.estadoTexto\(v, \{ estado: false \}\)/,
    "static/root/admin-app.js": /Format\.estadoTexto\(s, \{asistencia:false\}\)[\s\S]*Format\.estadoTono\(s, \{asistencia:false\}\)/,
  };
  for (const [rel, re] of Object.entries(uses)) assert.match(read(rel), re, rel);
});

test("one map, one markup, one look", async () => {
  const F = await import(new URL(SOURCE, root));
  // The request's word and the appointment's word; the tone is the state's.
  assert.equal(F.estadoTexto("aprobada"), "Aprobada");
  assert.equal(F.estadoTexto("aprobada", { como: "turno" }), "Confirmado");
  assert.equal(F.estadoTexto({ estado: "cancelada", cancelada_por: "hsi" }, { hsi: true }), "Cancelado en HSI");
  assert.equal(F.estadoTexto({ estado: "cancelada", cancelada_por: "hsi" }), "Cancelada");
  // The marked attendance wins, unless the screen shows the request's own state.
  assert.equal(F.estadoTexto({ estado: "aprobada", asistencia: "presente" }), "Atendió");
  assert.equal(F.estadoTexto({ estado: "aprobada", asistencia: "ausente" }, { asistencia: false }), "Aprobada");
  // The reminder's answer only where asked for; nothing to say → "".
  assert.equal(F.estadoTexto({ estado: "aprobada", confirmacion: "si" }, { confirmacion: true, estado: false }), "Confirmó");
  assert.equal(F.estadoTexto({ estado: "aprobada", confirmacion: "no" }, { confirmacion: true, estado: false }), "Avisó que no viene");
  assert.equal(F.estadoHtml({ estado: "aprobada" }, { confirmacion: true, estado: false }), "");
  // An unknown wire value reads as itself, in a neutral badge.
  assert.equal(F.estadoTexto("en_revision"), "en_revision");
  assert.equal(F.estadoTono("en_revision"), "none");
  assert.deepEqual(["pendiente", "aprobada", "rechazada", "cancelada"].map((e) => F.estadoTono(e)), ["warn", "ok", "bad", "none"]);
  assert.equal(F.estadoHtml({ estado: "rechazada" }, { como: "turno", cls: "x-st", title: 'a"b' }),
    '<span class="adm-status adm-status--bad x-st" title="a&quot;b">Rechazado</span>');
  const css = read("static/root/admin-direct.css");
  assert.match(css, /\.adm-status\{display:inline-flex;align-items:baseline;gap:6px;white-space:nowrap;\}/);
  assert.match(css, /\.adm-status--ok::before\{background:var\(--done\);\}/);
  assert.match(css, /\.adm-status--warn::before\{background:var\(--warn\);\}/);
  assert.match(css, /\.adm-status--bad::before\{background:var\(--danger\);\}/);
  // The retired per-screen looks are gone.
  assert.doesNotMatch(css, /chip-est-|\.mt-estado \.attendance-dot/);
});
