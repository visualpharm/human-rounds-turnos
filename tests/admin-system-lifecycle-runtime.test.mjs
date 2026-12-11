// Runtime ownership regression tests for the direct System controller.  These
// import the complete native controller: no controller function is
// copied or exported by the fixture.  A native replacement must keep the same
// externally observable lifecycle and session-boundary behavior.
import assert from "node:assert/strict";
import test from "node:test";
import { mount } from "../static/platform/admin-system.mjs";
import { installEmptyState } from "./helpers/shell-empty-state.mjs";

const tick = () => new Promise((resolve) => setImmediate(resolve));
async function settle(turns = 6) {
  for (let turn = 0; turn < turns; turn += 1) await tick();
}
function deferred() {
  let resolve, reject;
  const promise = new Promise((done, fail) => { resolve = done; reject = fail; });
  return { promise, resolve, reject };
}
function response({ status = 200, body = {} } = {}) {
  return { status, ok: status >= 200 && status < 300, json: () => Promise.resolve(body) };
}

class Element {
  constructor(id = "") {
    this.id = id;
    this.isConnected = true;
    this.innerHTML = "";
    this.textContent = "";
    this.title = "";
    this.style = {};
    this.attributes = new Map();
  }
  setAttribute(name, value) { this.attributes.set(name, String(value)); }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
}

function systemFixture({ fetches, confirmar = () => Promise.resolve(false) }, t) {
  let system = new Element("sec-sistema");
  const badge = new Element("nav-sistema-badge");
  const byId = new Map([["sec-sistema", system], ["nav-sistema-badge", badge]]);
  const document = {
    readyState: "complete",
    head: { appendChild(node) { if (node.id) byId.set(node.id, node); } },
    createElement() { return new Element(); },
    getElementById(id) { return byId.get(id) || null; },
    replaceSystem(next) { system.isConnected = false; system = next; byId.set("sec-sistema", next); },
  };
  let requestCount = 0;
  const previous = Object.fromEntries(["window", "document", "fetch", "__systemConfirm"].map(k => [k, Object.getOwnPropertyDescriptor(globalThis, k)]));
  const handles = [];
  globalThis.__systemConfirm = confirmar;
  globalThis.document = document;
  globalThis.window = installEmptyState({ SANA_STATIC: {
    "platform/admin-session.mjs": "data:text/javascript,export const confirmar=(r)=>globalThis.__systemConfirm(r)",
    "platform/i18n.mjs": "data:text/javascript,export const t=(key,vars,fallback)=>fallback",
    "platform/admin-title.mjs": new URL("../static/platform/admin-title.mjs", import.meta.url).href,
  } });
  const signals = [];
  globalThis.fetch = (url, options) => {
      assert.equal(url, "/api/admin/system");
      assert.equal(options.credentials, "same-origin");
      signals.push(options.signal);
      requestCount += 1;
      const next = fetches.shift();
      assert.ok(next, "the actual controller made no unexpected status request");
      return next;
  };
  t.after(() => {
    handles.forEach(dispose => dispose());
    for (const [key, descriptor] of Object.entries(previous)) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  });
  return {
    document, badge, get system() { return system; },
    requests: () => requestCount,
    signals,
    execute(options) { const dispose = mount(system, options); handles.push(dispose); return dispose; },
  };
}

const FRESH = {
  estado: "ok", ok: 1, total: 1,
  clusters: [{ estado: "warn", titulo: "Fresh status", resumen: "Current result", items: [{
    label: "Mail", valor: "Pending", estado: "warn", campo: "MAILGUN_DOMAIN",
  }] }],
};
const STALE = {
  estado: "error", ok: 0, total: 1,
  clusters: [{ estado: "error", titulo: "Stale status", items: [] }],
};

test("a delayed old System response cannot repaint a replacement #sec-sistema", async (t) => {
  const oldResponse = deferred();
  const page = systemFixture({ fetches: [oldResponse.promise, Promise.resolve(response({ body: FRESH }))] }, t);
  page.execute();
  await settle();
  assert.equal(page.system.innerHTML.includes("Cargando"), true, "the first actual controller owns the old loading shell");

  // Simulate the direct screen being replaced and booted again before its
  // original request settles.  Both runs execute the real controller source.
  const replacement = new Element("sec-sistema");
  page.document.replaceSystem(replacement);
  page.execute();
  await settle();
  assert.match(replacement.innerHTML, /Fresh status/);
  assert.match(replacement.innerHTML, /\/admin\/settings\?field=MAILGUN_DOMAIN/);

  oldResponse.resolve(response({ body: STALE }));
  await settle();
  assert.doesNotMatch(replacement.innerHTML, /Stale status/, "a settled obsolete request must not target the new System host");
  assert.match(replacement.innerHTML, /Fresh status/);
  assert.equal(page.badge.textContent, "100%", "obsolete responses cannot overwrite the current badge");
});

for (const outcome of ["success", "failure", "unauthorized"]) {
  test(`same-host remount aborts and ignores old ${outcome}`, async (t) => {
    const old = deferred();
    let confirmations = 0;
    const page = systemFixture({ fetches: [old.promise, Promise.resolve(response({ body: FRESH }))],
      confirmar: async () => { confirmations++; return true; } }, t);
    page.execute();
    await settle();
    const latest = page.execute();
    await latest.ready;
    assert.equal(page.signals[0].aborted, true);
    if (outcome === "failure") old.reject(new Error("offline"));
    else old.resolve(response(outcome === "unauthorized" ? { status: 401 } : { body: STALE }));
    await settle();
    assert.match(page.system.innerHTML, /Fresh status/);
    assert.equal(page.badge.textContent, "100%");
    assert.equal(confirmations, 0);
    assert.equal(page.requests(), 2);
  });
}

test("dispose before dependencies settle makes no request or DOM mutation", async (t) => {
  const page = systemFixture({ fetches: [] }, t);
  page.system.innerHTML = "preserved";
  const dispose = page.execute();
  dispose(); dispose();
  await dispose.ready;
  assert.equal(page.requests(), 0);
  assert.equal(page.system.innerHTML, "preserved");
});

for (const status of [403, 500, "offline", "invalid-json-shape"]) {
  test(`${status} remains a visible local failure and a fresh mount recovers`, async (t) => {
    const failed = deferred();
    let confirmations = 0;
    const page = systemFixture({ fetches: [failed.promise, Promise.resolve(response({ body: FRESH }))],
      confirmar: async () => { confirmations++; return false; } }, t);
    const first = page.execute();
    await settle();
    if (status === "offline") failed.reject(new Error("offline"));
    else failed.resolve(response(status === "invalid-json-shape" ? { body: {} } : { status }));
    await first.ready;
    assert.match(page.system.innerHTML, /role="alert"/);
    assert.equal(confirmations, status === 403 ? 1 : 0);
    await page.execute().ready;
    assert.match(page.system.innerHTML, /Fresh status/);
    assert.doesNotMatch(page.system.innerHTML, /role="alert"/);
  });
}

test("a confirmed admin-session transition does not paint the System generic error", async (t) => {
  let confirmations = 0;
  const page = systemFixture({
    fetches: [Promise.resolve(response({ status: 401, body: { error: "no_autenticado" } }))],
    confirmar(result) {
      confirmations += 1;
      assert.equal(result.status, 401);
      return Promise.resolve(true);
    },
  }, t);
  page.system.innerHTML = "<p>existing direct screen</p>";
  page.execute();
  await settle();
  assert.equal(confirmations, 1, "the shared session boundary receives the actual 401 response once");
  assert.doesNotMatch(page.system.innerHTML, /No se pudo cargar el estado del sistema/, "a redirecting session transition owns the screen; System must not overwrite it");
});

test("an authorized System response renders cards, badge, and the settings deep link", async (t) => {
  const page = systemFixture({ fetches: [Promise.resolve(response({ body: FRESH }))] }, t);
  page.execute();
  await settle();
  assert.equal(page.requests(), 1, "one direct mount makes one status request");
  assert.match(page.system.innerHTML, /Fresh status/);
  assert.match(page.system.innerHTML, /Pending/);
  assert.match(page.system.innerHTML, /href="\/admin\/settings\?field=MAILGUN_DOMAIN"/);
  assert.equal(page.badge.textContent, "100%");
});

test("Estado opens on the flagged rows, errors first; the healthy rows of a flagged cluster fold (16.11)", async (t) => {
  // ui-expert review 16.11: five healthy rows (Servidor…Recordatorios) of a
  // flagged cluster stood above the first one that asks for a hand.
  const body = { ok: 1, total: 3, clusters: [
    { clave: "app", estado: "warn", titulo: "Aplicación", items: [
      { label: "Servidor", valor: "Funcionando", estado: "ok" },
      { label: "Recordatorios", valor: "Enviando", estado: "ok" },
      { label: "Lista de espera", valor: "Apagado", estado: "warn" },
    ] },
    { clave: "mail", estado: "error", titulo: "Email", items: [{ label: "Proveedor", valor: "Sin configurar", estado: "error" }] },
    { clave: "dom", estado: "ok", titulo: "Dominio", items: [{ label: "Dominio", valor: "demo.example", estado: "ok" }] },
  ] };
  const page = systemFixture({ fetches: [Promise.resolve(response({ body }))] }, t);
  await page.execute().ready;
  await settle();
  const html = page.system.innerHTML;
  const fold = html.indexOf('<details class="sis-rest"');
  assert.ok(fold > 0, "the healthy rows wait behind «Sin novedades»");
  const onTop = html.slice(0, fold), folded = html.slice(fold);
  assert.ok(onTop.indexOf("Sin configurar") < onTop.indexOf("Apagado"), "the error comes before the warning");
  assert.doesNotMatch(onTop, /Funcionando|Enviando|demo\.example/);
  assert.match(folded, /Aplicación[\s\S]*Funcionando[\s\S]*Enviando/, "the healthy rows keep their cluster title");
  assert.doesNotMatch(folded, /Apagado|Sin configurar/);
});

test("a flagged cluster is ONE [data-cluster] card that keeps its neutral rows; the folded half is data-cluster-rest (16.11)", async (t) => {
  // hsi-disabled.spec step 10: the HSI card holds the mode and the centers'
  // numbers. The fold of 16.11 put «Modo» (neutral, «na») in a second card with
  // the same data-cluster, so `[data-cluster="hsi"]` found two.
  const body = { ok: 1, total: 2, clusters: [
    { clave: "hsi", estado: "warn", titulo: "HSI (turnos)", items: [
      { label: "Modo", valor: "Desactivado", estado: "na" },
      { label: "Instituciones en HSI", valor: "0 de 5 centros con número", estado: "warn" },
    ] },
    { clave: "app", estado: "warn", titulo: "Aplicación", items: [
      { label: "Servidor", valor: "Funcionando", estado: "ok" },
      { label: "Lista de espera", valor: "Apagado", estado: "warn" },
    ] },
  ] };
  const page = systemFixture({ fetches: [Promise.resolve(response({ body }))] }, t);
  await page.execute().ready;
  await settle();
  const html = page.system.innerHTML;
  for (const clave of ["hsi", "app"]) {
    assert.equal(html.split('data-cluster="' + clave + '"').length - 1, 1, "one element per cluster carries data-cluster=" + clave);
  }
  assert.equal(html.split('data-cluster-rest="app"').length - 1, 1, "the healthy half of a flagged cluster is marked apart");
  assert.equal(html.split('data-cluster-rest="hsi"').length - 1, 0, "a cluster with nothing green folds nothing");
  const fold = html.indexOf('<details class="sis-rest"');
  const onTop = html.slice(0, fold);
  assert.match(onTop, /Desactivado[\s\S]*0 de 5 centros con número/, "the neutral mode stays with the flag it explains");
  assert.doesNotMatch(onTop, /Funcionando/);
});
