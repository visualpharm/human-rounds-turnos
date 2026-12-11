// Agent usability study 2026-11-29, round 21. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import test from "node:test";
import assert from "node:assert/strict";
import * as Search from "../static/platform/search.mjs";
import * as Hours from "../static/platform/hours.mjs";
import * as Week from "../static/platform/week.mjs";
import { readFileSync } from "node:fs";
import * as Requests from "../static/platform/account-requests.mjs";

// J5: «no encontré cómo activar un aviso por un turno anterior» — the
// receipt and the pending card of Mis turnos had no waitlist checkbox.
test("the waitlist checkbox is one shared piece the receipt mounts too", async () => {
  const el = (attrs) => ({ attrs, checked: false, style: {}, innerHTML: "", handlers: {},
    addEventListener(ev, fn) { this.handlers[ev] = fn; },
    appendChild(n) { this.innerHTML += n.textContent || ""; } });
  const box = el(), msg = el();
  const host = {
    isConnected: true, _html: "",
    set innerHTML(v) { this._html = v; }, get innerHTML() { return this._html; },
    querySelector: (sel) => (sel === "[data-le]" ? box : sel === "[data-le-msg]" ? msg : null),
  };
  const sent = [];
  globalThis.document = { createTextNode: (t) => ({ textContent: t }) };
  globalThis.fetch = async (url, init) => { sent.push([url, JSON.parse(init.body)]); return { ok: true, json: async () => ({ ok: true }) }; };
  Requests.waitlistToggle(host, { id: 41, lista_espera_activo: false }, { T: (k, v, f) => f });
  assert.match(host.innerHTML, /Avisame si se libera un turno antes/);
  box.handlers.change({ target: { checked: true } });
  await new Promise((r) => setTimeout(r, 0));
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(sent, [["/api/requests/41/waitlist", { activo: true }]]);
  assert.match(msg.innerHTML, /te avisamos por email/);
  const service = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
  assert.match(service, /m\.waitlistToggle\(wl, \{ id: Number\(resp\.id\)/);
  // the pending branch of the one appointment card offers it too, not only the approved one
  const cards = readFileSync(new URL("../static/platform/appointment-card.mjs", import.meta.url), "utf8");
  const pending = cards.slice(cards.indexOf('} else if (st === "pending"'), cards.indexOf("} else if (past"));
  assert.match(pending, /if \(fechaConcreta\(it\)\) waitlist = '<div class="pt-wl" data-wl><\/div>';/);
});

// J6: «No pudimos verificar que sos una persona. Volvé a subir la orden» in a
// green box, while Cloudflare only wanted its checkbox ticked.
test("the wizard asks for the tick and keeps the chosen order", () => {
  const src = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");
  assert.match(src, /if \(TS && mounted && uploadStepIsCurrent\(\)\) waitForTick\(waiting\);/);
  assert.match(src, /TS\.token\(180000\)\.then\(function \(t\) \{\s+if \(mine !== tickWait \|\| !uploadStepIsCurrent\(\)\) return;\s+if \(t\) \{ analyze\(file, t\); return; \}[^;]*showTurnstileMountError\(\);/);
  // the retry file is always taken, so a stale one never outlives the step
  assert.match(src, /var retryFile = takeTurnstileRetry\(\);\s+var queued = takePendingUploadFile\(\) \|\| retryFile;/);
  assert.doesNotMatch(src, /wz-soft" style="color:var\(--accent\)/);
  const es = JSON.parse(readFileSync(new URL("../locales/es/service.json", import.meta.url), "utf8"));
  assert.match(es["service.analyze.turnstile_tick"], /Marcá la casilla/);
});

// J4: «Lunes de 8Hs (odontopediatría)» read as everyone's 08:00 in the hours
// box and in «Abre mañana»; who an opening is for now stays next to its hour.
test("an opening for children says so in the weekly box", () => {
  const week = Hours.parse("Lunes de 8Hs (odontopediatría), Miércoles de 8Hs (odontopediatría), Jueves de 8Hs, Viernes de 8Hs");
  const lines = Week.bloques(week).map((b) => b.label + " · " + b.horas.join(", "));
  assert.ok(lines.some((l) => /Lunes/.test(l) && /odontopediatría/.test(l)), lines.join(" | "));
  assert.ok(lines.some((l) => /Jueves/.test(l) && !/odontopediatría/.test(l)), lines.join(" | "));
});

// c1: «hace dos años que no me hago el papanicolaou … no tengo obra social ni
// ningun papel» kept «social» (two names, against the Pap's many rows) and
// listed only Trabajo Social and Grupo terapéutico.
test("how the patient pays never says what the sentence asks for", () => {
  const rows = [
    { nombre: "Trabajo Social", palabras: ["redes de cuidado"] },
    { nombre: "Grupo terapéutico", palabras: ["contención social"] },
    { nombre: "Ginecología", palabras: ["papanicolaou", "control ginecológico"] },
    { nombre: "Ginecología - Pre y postoperatorio", palabras: ["papanicolaou"] },
    { nombre: "Salud de la mujer", palabras: ["papanicolaou", "PAP"] },
    { nombre: "Medicina general", palabras: ["papanicolaou", "control"], horario: "Todos los días de 8 a 12" },
    { nombre: "Cardiología", palabras: ["corazón"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: (r.palabras || []).concat(r.horario || []) });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const names = (q) => Search.buscar(rows, Search.reducirQuery(q, contar, "es") || q, campos, "es").map((r) => r.nombre);
  const pap = names("hace dos años que no me hago el papanicolaou me dijeron que lo repita todos los años y " +
                    "quiero hacerlo antes de fin de año no tengo obra social ni ningun papel");
  assert.ok(pap.includes("Salud de la mujer") && pap.includes("Ginecología"), pap.join(", "));
  assert.ok(!pap.includes("Trabajo Social"), pap.join(", "));
  assert.ok(pap.length > 1, "«todos los años» does not narrow it to one timetable: " + pap.join(", "));
  assert.deepEqual(names("necesito un turno con el cardiologo y no tengo obra social"), ["Cardiología"]);
  // the social worker is still found by name
  assert.ok(names("quiero hablar con una trabajadora social").includes("Trabajo Social"));
});
