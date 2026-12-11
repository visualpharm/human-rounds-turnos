// Agent usability study 2026-11-28, round 8. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { card, prepBox } from "./lineage/appointment-card.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");
const between = (src, a, b) => {
  const i = src.indexOf(a);
  const j = src.indexOf(b, i + 1);
  assert.ok(i >= 0 && j > i, "slice " + a + " .. " + b);
  return src.slice(i, j);
};
const T = (_k, vars, s) => String(s).replace(/\{(\w+)\}/g, (_m, k) => (vars && vars[k] != null ? vars[k] : ""));
const esc = (s) => String(s);

// J108: the grid opened for one person marks them and keeps the others and «Cualquiera».
test("a preferred person's grid keeps the choice of who attends", () => {
  const service = read("app/modules/turnos/service.mjs");
  const body = between(service, "function quienLink(medicoId, texto)", "// «Jueves 3, 08:00»");
  const window = { location: { search: "?slots=1&medico=a" } };
  const quienes = new Function("window", "servicio", "esc", "T", body + "\nreturn quienesHtml;")(
    window, { id: "eco" }, esc, T);
  const html = quienes([{ id: "a", nombre: "Ana Pérez" }, { id: "b", nombre: "Beto Gómez" }], "a");
  assert.ok(html.includes('<strong aria-current="true">Ana Pérez</strong>'), html);
  assert.ok(html.includes('href="/service/eco/book?slots=1&medico=b"'), html);
  assert.ok(html.includes('href="/service/eco/book?slots=1">Cualquiera</a>'), html);
  for (const lang of ["es", "en"]) assert.ok(JSON.parse(read("locales/" + lang + "/service.json"))["service.slots.pick_any"], lang);
  // on a move «Cualquiera» keeps an empty medico=, which the move respects
  const onMove = new Function("window", "servicio", "esc", "T", body + "\nreturn quienesHtml;")(
    { location: { search: "?slots=1&change=9&medico=a" } }, { id: "eco" }, esc, T);
  assert.ok(onMove([{ id: "a", nombre: "Ana" }, { id: "b", nombre: "Beto" }], "a")
    .includes('href="/service/eco/book?slots=1&change=9&medico=">Cualquiera</a>'));
  assert.match(service, /if \(!PREFERRED_MEDICO && !medicoEnUrl && suMedico\)/);
});

// J107: a time picked off a doctor's page skips the grid; the limit notice waits on Confirmá.
test("the limit notice also shows on Confirmá", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.match(service, /var card = \$\("\.wz-card--slots", dest\) \|\| \$\("\.wz-confirm-main", dest\);/);
  assert.equal((service.match(/mostrarLimite\(host\);/g) || []).length, 2);
});

// J104: the guide under an order's upload says the order's fasting wins.
test("the guide shown with an order says the order's fasting wins", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.match(service, /prepCardHtml\(Prep \? Prep\.paraModo\(entry, servicio && servicio\.modo, servicio\) : entry, true\)/);
  for (const lang of ["es", "en"]) {
    assert.ok(JSON.parse(read("locales/" + lang + "/mail.json"))["mail.prep.order_fasting_wins"], lang);
    assert.ok(JSON.parse(read("locales/" + lang + "/service.json"))["service.prep.order_fasting_wins"], lang);
  }
});

// J114: the example searches step aside under a typed query.
test("search examples hide while a query is typed", () => {
  const listing = read("static/platform/listing.mjs");
  assert.ok(listing.includes(`'<p class="lst-examples"' + (state.q ? " hidden" : "")`));
  assert.ok(listing.includes("if (ejemplos) ejemplos.hidden = !!state.q;"));
  assert.ok(read("static/platform/listing.css").includes(".lst-examples[hidden]{display:none;}"));
});

// J109: going back to the home page draws the last lists at once, then the fresh ones.
test("the home page keeps its lists for the way back", async () => {
  const html = read("templates/index.html");
  const body = between(html, "function homeJson(url)", "function redrawWith(");
  const store = {};
  const sessionStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = v; } };
  let answer = '[{"id":"a"}]';
  const fetch = async () => ({ ok: true, text: async () => answer });
  const homeJson = new Function("sessionStorage", "fetch", "document", body + "\nreturn homeJson;")(
    sessionStorage, fetch, { documentElement: { lang: "es" } });
  const first = homeJson("/api/services");
  assert.equal(first.later, null);
  assert.deepEqual(await first.now, [{ id: "a" }]);
  answer = '[{"id":"a"},{"id":"b"}]';
  const back = homeJson("/api/services");
  assert.deepEqual(await back.now, [{ id: "a" }]);
  assert.deepEqual(await back.later, [{ id: "a" }, { id: "b" }]);
  const same = homeJson("/api/services");
  await assert.rejects(same.later);
});

// J110: the cancel question names the service, the doctor and the day.
test("the cancel question says which turno it cancels", () => {
  const src = read("static/platform/account-requests.mjs");
  const que = new Function("nombreServicio", "T", "turnoTexto", "turnoDt",
    between(src, "function turnoQue(it)", "function cancelacionTexto(") + "\nreturn turnoQue;")(
    () => "Ecografía", T, (t) => (t ? "jueves 3, 08:00" : ""), (it) => it.turno_dt);
  const confirm = new Function("T", "esc", between(src, "function cancelConfirmHtml(it, que)", "function openInterviewSide(") +
    "\nreturn cancelConfirmHtml;")(T, esc);
  const it = { estado: "aprobada", turno_dt: "x", medico_asignado: "Ana Ruiz" };
  assert.ok(confirm(it, que(it)).includes("¿Cancelar el turno de Ecografía, con Ana Ruiz: jueves 3, 08:00?"));
  const pend = { estado: "pendiente", medico_pedido: "Beto Gómez" };
  assert.ok(confirm(pend, que(pend)).includes("¿Cancelar la solicitud de Ecografía, con Beto Gómez?"));
  assert.ok(confirm({ estado: "aprobada" }).includes("¿Cancelar el turno?"));
  assert.match(src, /cancelConfirmHtml\(it, turnoQue\(it\)\)/);
});

// J111: a cancelled card keeps who and where.
test("a cancelled card still says the doctor and the center", () => {
  // The real card: a cancelled row — approved or still pending when it was
  // cancelled — names the doctor (assigned or picked) and the center.
  const C = card({ dates: null, centers: { hospital: { name: "Hospital", address: "Av. Shaw 250" } } });
  const draw = (it) => C.cardHtml({ id: 1, estado: "cancelada", cancelada_por: "paciente", servicio_id: "svc", centro_slug: "hospital", ...it }, { idx: 0 });
  for (const quien of [{ medico_asignado: "Dra. Uno" }, { medico_pedido: "Dra. Uno" }]) {
    const html = draw(quien);
    assert.match(html, /^<section class="req req-muted req-st-previous"/);
    assert.match(html, /<div class="pt-medico">Dra\. Uno<\/div><div class="pt-lugar"><a class="pt-centro" href="\/center\/hospital">Hospital<\/a><\/div>/);
  }
  assert.match(draw({}), /<div class="pt-lugar"><a class="pt-centro" href="\/center\/hospital">Hospital<\/a><\/div>/, "no doctor: the center alone");
});
