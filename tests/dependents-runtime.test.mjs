// Real-import behavioral tests for static/platform/dependents.mjs.
// A source scan cannot prove selection, cancel-during-ready, or the
// native Account DOB control. This file drives the actual named exports.
import test from "node:test";
import assert from "node:assert/strict";
import {
  renderAgregar, renderElegir, renderCuenta, renderSelector, plan,
} from "../static/platform/dependents.mjs";
import * as Account from "../static/platform/account-form.mjs";
import { until } from "./helpers/wait.mjs";

const HOY = new Date("2026-07-08T12:00:00");
const hijoA = {
  dni: "50000001", nombre: "Lila", apellido: "López", nacimiento: "2018-06-15", vinculo: "hijo",
};
const hijoB = {
  dni: "50000002", nombre: "Mauro", apellido: "López", nacimiento: "2014-03-02", vinculo: "hijo",
};
const titular = {
  dni: "27888999", nombre: "Ana", apellido: "López", nacimiento: "1979-06-01",
};

function descendants(node) {
  const out = [];
  function walk(n) {
    for (const child of n.children || []) {
      out.push(child);
      walk(child);
    }
  }
  walk(node);
  return out;
}

function parseAttrs(raw) {
  const attrs = { dataset: {} };
  const re = /([:@\w-]+)(?:=(?:"([^"]*)"|'([^']*)'))?/g;
  let m;
  while ((m = re.exec(raw))) {
    const name = m[1];
    const value = m[2] != null ? m[2] : (m[3] != null ? m[3] : "");
    if (name === "id") attrs.id = value;
    else if (name === "class") attrs.className = value;
    else if (name === "type") attrs.type = value;
    else if (name === "name") attrs.name = value;
    else if (name === "href") attrs.href = value;
    else if (name === "value") attrs.value = value;
    else if (name.startsWith("data-")) attrs.dataset[name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = value;
  }
  return attrs;
}

function makeNode(tag, attrs, documentRef) {
  const node = {
    tagName: String(tag).toUpperCase(),
    id: attrs.id || "",
    className: attrs.className || "",
    name: attrs.name || "",
    type: attrs.type || "",
    href: attrs.href || "",
    value: attrs.value || "",
    disabled: false,
    checked: false,
    hidden: false,
    isConnected: true,
    parentNode: null,
    children: [],
    dataset: { ...(attrs.dataset || {}) },
    style: {},
    classList: {
      contains(cls) { return (" " + node.className + " ").includes(" " + cls + " "); },
      add(cls) { if (!node.classList.contains(cls)) node.className = (node.className + " " + cls).trim(); },
    },
    _listeners: {},
    _html: "",
    textContent: "",
    addEventListener(type, fn) { (node._listeners[type] ||= []).push(fn); },
    dispatchEvent(event) {
      const ev = event || {};
      if (typeof ev.preventDefault !== "function") ev.preventDefault = () => { ev.defaultPrevented = true; };
      ev.target = ev.target || node;
      ev.type = ev.type || "click";
      (node._listeners[ev.type] || []).forEach((fn) => fn(ev));
    },
    click() { node.dispatchEvent({ type: "click" }); },
    focus() {},
    appendChild(child) {
      child.parentNode = node;
      child.isConnected = node.isConnected;
      node.children.push(child);
      if (child.id) documentRef._byId.set(child.id, child);
      return child;
    },
    contains(other) {
      if (other === node) return true;
      return descendants(node).includes(other);
    },
    querySelector(sel) { return queryAll(node, sel)[0] || null; },
    querySelectorAll(sel) { return queryAll(node, sel); },
    getAttribute(name) {
      if (name === "id") return node.id;
      if (name === "href") return node.href;
      if (name === "class") return node.className;
      if (name.startsWith("data-")) return node.dataset[name.slice(5)] || "";
      return "";
    },
  };
  Object.defineProperty(node, "innerHTML", {
    get() { return node._html; },
    set(html) {
      for (const child of node.children) child.isConnected = false;
      node._html = String(html);
      node.children = parseFragment(String(html), node, documentRef);
      node.textContent = String(html).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();
    },
  });
  if (node.id) documentRef._byId.set(node.id, node);
  return node;
}

function parseFragment(html, parent, documentRef) {
  const kids = [];
  const re = /<(\w+)([^>]*)>/g;
  let m;
  while ((m = re.exec(html))) {
    const child = makeNode(m[1], parseAttrs(m[2] || ""), documentRef);
    child.parentNode = parent;
    kids.push(child);
    if (child.id) documentRef._byId.set(child.id, child);
  }
  return kids;
}

function queryAll(root, sel) {
  const all = [root, ...descendants(root)];
  if (sel.includes(":checked")) {
    return queryAll(root, sel.replace(":checked", "")).filter((n) => n.checked);
  }
  if (sel.startsWith("#")) return all.filter((n) => n.id === sel.slice(1));
  const nameMatch = sel.match(/^(?:(\w+))?\[name="([^"]+)"\]$/);
  if (nameMatch) {
    const tag = nameMatch[1];
    const name = nameMatch[2];
    return all.filter((n) => (!tag || n.tagName === tag.toUpperCase()) && n.name === name);
  }
  if (sel.startsWith(".")) {
    const classes = sel.slice(1).split(".").filter(Boolean);
    return all.filter((n) => classes.every((cls) => (" " + n.className + " ").includes(" " + cls + " ")));
  }
  return all.filter((n) => n.tagName === sel.toUpperCase());
}

function installDom() {
  const previous = { window: global.window, document: global.document, fetch: global.fetch };
  const byId = new Map();
  const documentRef = { _byId: byId };
  const head = makeNode("head", {}, documentRef);
  const body = makeNode("body", {}, documentRef);
  const document = {
    _byId: byId,
    head,
    body,
    documentElement: { lang: "es" },
    readyState: "complete",
    getElementById(id) { return byId.get(id) || null; },
    createElement(tag) { return makeNode(tag, {}, documentRef); },
    querySelector(sel) { return queryAll({ children: [head, body] }, sel)[0] || null; },
    querySelectorAll(sel) { return queryAll({ children: [head, body] }, sel); },
    addEventListener() {},
    removeEventListener() {},
  };
  documentRef._byId = byId;
  const host = makeNode("div", { id: "host" }, documentRef);
  host.isConnected = true;
  body.appendChild(host);
  global.document = document;
  globalThis.document = document;
  global.window = {
    document,
    location: { href: "http://127.0.0.1/account#deps" },
    confirm: () => true,
  };
  globalThis.window = global.window;
  const posts = [];
  const people = [];
  global.fetch = async (url, opts = {}) => {
    const path = String(url);
    const method = (opts.method || "GET").toUpperCase();
    if (path.includes("/api/account/dependents/delete") && method === "POST") {
      const bodyJson = JSON.parse(opts.body || "{}");
      const idx = people.findIndex((p) => p.dni === bodyJson.dni);
      if (idx >= 0) people.splice(idx, 1);
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    }
    if (path.includes("/api/account/dependents") && method === "POST") {
      posts.push(JSON.parse(opts.body || "{}"));
      const created = { ...posts[posts.length - 1], dni: posts[posts.length - 1].dni || "50111000" };
      people.push(created);
      return { ok: true, status: 200, json: async () => ({ dependiente: created }) };
    }
    if (path.includes("/api/account/dependents")) {
      return { ok: true, status: 200, json: async () => ({ dependientes: people.slice() }) };
    }
    return { ok: true, status: 200, json: async () => ({}) };
  };
  return {
    host,
    posts,
    people,
    restore() {
      global.window = previous.window;
      global.document = previous.document;
      global.fetch = previous.fetch;
    },
  };
}

async function flush() {
  await Promise.resolve();
  await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
}

async function waitForDobReady(host) {
  await until(() => {
    const save = host.querySelector(".dep-save");
    const msg = host.querySelector("#dep-msg");
    if (save && save.disabled === false) return true;
    if (msg && /No pudimos cargar el control de fecha/.test(msg.textContent || "")) {
      throw new Error("native Account control failed: " + msg.textContent);
    }
    return false;
  }, "the native Account control unlocks submit");
}

test("renderElegir paints age-eligible people and selection returns that person", async () => {
  const world = installDom();
  try {
    let selected = null;
    renderElegir(world.host, {
      aptos: [hijoA, hijoB],
      lede: "Elegí quién va a recibir la atención.",
      onSelect: (p) => { selected = p; },
    });
    const html = world.host.innerHTML;
    assert.match(html, /Lila López/);
    assert.match(html, /Mauro López/);
    const choices = world.host.querySelectorAll(".dep-choice");
    assert.equal(choices.length, 2);
    choices[1].click();
    assert.equal(selected, hijoB);
  } finally {
    world.restore();
  }
});

test("renderAgregar becomes submittable after the native Account control, and cancel is final", async () => {
  const world = installDom();
  try {
    assert.equal(typeof Account.dobField, "function");
    assert.equal(typeof Account.parseFlexibleDate, "function");
    let added = null;
    let cancelled = 0;
    renderAgregar(world.host, {
      lede: "Agregalo una vez",
      onAdded: (p) => { added = p; },
      onCancel: () => { cancelled += 1; world.host.innerHTML = ""; },
    });
    assert.match(world.host.innerHTML, /id="dep-form"/);
    const save = world.host.querySelector(".dep-save");
    const cal = world.host.querySelector("#dep-calbtn");
    assert.equal(save.disabled, true, "submit stays closed until the native DOB control is ready");
    assert.equal(cal.disabled, true);
    assert.match(world.host.querySelector("#dep-msg").textContent, /Preparando el control de fecha/);

    await waitForDobReady(world.host);
    assert.equal(save.disabled, false, "the real Account dobField must unlock submit");
    assert.equal(cal.disabled, false);
    assert.equal(world.host.querySelector("#dep-msg").textContent, "");

    world.host.querySelector(".dep-cancel").click();
    assert.equal(cancelled, 1);
    assert.equal(world.host.querySelector("#dep-form"), null);
    assert.equal(added, null);
    assert.equal(world.posts.length, 0);
  } finally {
    world.restore();
  }
});

function fillForm(host) {
  const dniEl = host.querySelector("#dep-dni");
  if (dniEl) dniEl.value = "50123456";
  host.querySelector("#dep-nombre").value = "Lola";
  host.querySelector("#dep-apellido").value = "López";
  host.querySelector("#dep-nac").value = "01/01/2015";
  host.querySelectorAll('input[name="dep-sexo"]')[0].checked = true;
  const rel = host.querySelectorAll('input[name="dep-vinculo"]');
  if (rel.length) rel[0].checked = true;
  host.querySelector("#dep-ddjj").checked = true;
}

// Usability study 2026-11-26, round 2: a parent left «Sexo» unpicked and got
// the server's «sexo inválido (M, F o X)». Each missing field is named in
// plain words before anything is sent.
test("a missing field is named in plain words and nothing is sent", async () => {
  const world = installDom();
  try {
    renderAgregar(world.host, { onAdded: () => {}, onCancel: () => {} });
    await waitForDobReady(world.host);
    const submit = () => world.host.querySelector("#dep-form").dispatchEvent({ type: "submit" });
    const msg = () => world.host.querySelector("#dep-msg").textContent;
    // Each reason is said at its own field (usability round 6 J85), so the
    // line under the button stays empty.
    const at = (id) => {
      const el = world.host.querySelector(id);
      assert.ok(el, id + " must exist under its field");
      assert.equal(msg(), "");
      return el.textContent;
    };
    fillForm(world.host);
    if (world.host.querySelector("#dep-dni")) {
      world.host.querySelector("#dep-dni").value = "123";
      submit();
      assert.match(at("#dep-dni-err"), /Escribí el DNI con 7 u 8 números/);
      fillForm(world.host);
    }
    // The reason is announced, not only shown (the stub DOM keeps no markup
    // attributes, so the source is read).
    const src = (await import("node:fs")).readFileSync(new URL("../static/platform/dependents.mjs", import.meta.url), "utf8");
    assert.ok(src.includes('id="dep-msg" aria-live="polite"'));
    world.host.querySelector("#dep-nombre").value = "";
    submit();
    assert.match(at("#dep-name-err"), /Completá el nombre y el apellido/);
    assert.equal(world.host.querySelector("#dep-dni-err") ? world.host.querySelector("#dep-dni-err").textContent : "", "");
    assert.ok(!src.includes('placeholder="50123456"'), "no sample DNI that reads as already filled");
    fillForm(world.host);
    world.host.querySelectorAll('input[name="dep-sexo"]')[0].checked = false;
    submit();
    // Said at the field, not under the button (usability round 1, J5); the
    // general line is empty, and the next attempt clears the field's own.
    const sexErr = world.host.querySelector("#dep-sexo-err");
    if (sexErr) {
      assert.match(sexErr.textContent, /Elegí el sexo/);
      assert.equal(msg(), "");
    } else {
      assert.ok(src.includes('id="dep-sexo-err" aria-live="polite"'));
    }
    // The group is the shared tiles (a radiogroup named by its visible question).
    assert.ok(src.includes('id: "dep-sexo-seg", labelledBy: "dep-sexo-lab"'));
    assert.ok(src.includes('wireSexoDelNombre(host, "#dep-nombre", "#dep-sexo-seg")'));
    fillForm(world.host);
    world.host.querySelector("#dep-ddjj").checked = false;
    submit();
    assert.match(at("#dep-ddjj-err"), /Marcá la casilla/);
    await flush();
    assert.equal(world.posts.length, 0);
    fillForm(world.host);
    submit();
    await flush();
    assert.equal(world.posts.length, 1);
    assert.equal(world.posts[0].sexo, "F");
  } finally {
    world.restore();
  }
});

// Round 6 J85: the server's refusal is said at the field it names, and typing
// in that field clears it.
test("the server's DNI refusal shows at the DNI field and goes away on typing", async () => {
  const world = installDom();
  try {
    const normalFetch = global.fetch;
    global.fetch = (url, opts = {}) => {
      if (String(url).includes("/api/account/dependents") && (opts.method || "GET").toUpperCase() === "POST") {
        return Promise.resolve({ ok: false, status: 400, json: async () => ({ error: "Ese DNI ya es el titular de la cuenta" }) });
      }
      return normalFetch(url, opts);
    };
    renderAgregar(world.host, { onAdded: () => {}, onCancel: () => {} });
    await waitForDobReady(world.host);
    const dniEl = world.host.querySelector("#dep-dni");
    assert.ok(dniEl, "the Spanish form has a DNI field");
    fillForm(world.host);
    world.host.querySelector("#dep-form").dispatchEvent({ type: "submit" });
    await flush();
    await flush();
    assert.match(world.host.querySelector("#dep-dni-err").textContent, /titular de la cuenta/);
    assert.equal(world.host.querySelector("#dep-msg").textContent, "");
    world.host.querySelector("#dep-form").dispatchEvent({ type: "input", target: dniEl });
    assert.equal(world.host.querySelector("#dep-dni-err").textContent, "");
  } finally {
    world.restore();
  }
});

test("cancel after save begins never delivers a late dependent into the abandoned form", async () => {
  const world = installDom();
  try {
    let added = null;
    let cancelled = 0;
    let finishPost;
    const postStarted = new Promise((resolve) => { finishPost = resolve; });
    const normalFetch = global.fetch;
    global.fetch = (url, opts = {}) => {
      if (String(url).includes("/api/account/dependents") && (opts.method || "GET").toUpperCase() === "POST") {
        return postStarted;
      }
      return normalFetch(url, opts);
    };
    renderAgregar(world.host, {
      onAdded: (person) => { added = person; },
      onCancel: () => { cancelled += 1; world.host.innerHTML = ""; },
    });
    await waitForDobReady(world.host);
    fillForm(world.host);
    world.host.querySelector("#dep-form").dispatchEvent({ type: "submit" });
    await flush();
    world.host.querySelector(".dep-cancel").click();
    assert.equal(cancelled, 1);
    assert.equal(world.host.querySelector("#dep-form"), null);

    finishPost({ ok: true, status: 200, json: async () => ({
      dependiente: { dni: "50000003", nombre: "Lola", apellido: "López", nacimiento: "2015-01-01" },
    }) });
    await flush();
    assert.equal(added, null, "a late POST response must not re-enter the cancelled form's callback");
    assert.equal(world.host.querySelector("#dep-form"), null);
  } finally {
    world.restore();
  }
});

test("renderCuenta lists fetched people and the add path uses the native form", async () => {
  const world = installDom();
  world.people.push(hijoA);
  try {
    renderCuenta(world.host);
    await flush();
    assert.match(world.host.innerHTML, /Lila López/);
    assert.match(world.host.innerHTML, /Personas a cargo/);
    world.host.querySelector(".dep-add").click();
    assert.ok(world.host.querySelector("#dep-form"), "Add must paint the real form, not a second markup path");
    await waitForDobReady(world.host);
    assert.equal(world.host.querySelector(".dep-save").disabled, false);
  } finally {
    world.restore();
  }
});

test("renderSelector shows the holder by name and selecting a dependent returns them", async () => {
  const world = installDom();
  world.people.push(hijoA);
  try {
    let selected = null;
    renderSelector(world.host, { usuario: titular, onSelect: (p) => { selected = p; } });
    await flush();
    assert.match(world.host.innerHTML, /Ana López/);
    assert.match(world.host.innerHTML, /Lila López/);
    assert.doesNotMatch(world.host.innerHTML, />Yo</);
    const choices = world.host.querySelectorAll(".dep-choice");
    assert.equal(choices.length, 2);
    choices[1].click();
    assert.equal(selected.dni, hijoA.dni);
  } finally {
    world.restore();
  }
});

/* Usability round 5, #32: after choosing «Madre» the saved card showed only
   name, DNI and age — «no aparece que sea mi madre». The vínculo travels in
   the card's one meta line, and in every picker that lists a dependent;
   «otro» adds nothing and is never shown. */
const madre = {
  dni: "12345678", nombre: "Rosa", apellido: "Prueba", nacimiento: "1940-01-10", vinculo: "madre",
};
const otraPersona = {
  dni: "12345679", nombre: "Elsa", apellido: "Prueba", nacimiento: "1950-01-10", vinculo: "otro",
};

// Text of every <span class="dep-meta">…</span>, nested spans included
// (the copiable DNI is its own span), with the tags stripped.
function metaTexts(html) {
  const out = [];
  const open = '<span class="dep-meta">';
  let at = html.indexOf(open);
  while (at > -1) {
    let i = at + open.length, depth = 1;
    const start = i;
    while (depth > 0 && i < html.length) {
      if (html.startsWith("<span", i)) depth++;
      else if (html.startsWith("</span>", i)) { depth--; if (depth === 0) break; }
      i++;
    }
    out.push(html.slice(start, i).replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim());
    at = html.indexOf(open, i);
  }
  return out;
}

test("renderCuenta shows the relationship in the card's meta line, never for «otro»", async () => {
  const world = installDom();
  world.people.push(madre, otraPersona);
  try {
    renderCuenta(world.host);
    await flush();
    const metas = metaTexts(world.host.innerHTML);
    assert.equal(metas.length, 2);
    assert.match(metas[0], /^Madre, DNI 12\.345\.678, \d+ años$/);
    assert.doesNotMatch(metas[1], /Otr|Persona a cargo/);
    assert.match(metas[1], /^DNI 12\.345\.679, \d+ años$/);
  } finally {
    world.restore();
  }
});

test("renderElegir and renderSelector name the relationship of each dependent", async () => {
  const world = installDom();
  world.people.push(madre, otraPersona);
  try {
    renderElegir(world.host, { aptos: [madre, otraPersona], onSelect: () => {} });
    let metas = metaTexts(world.host.innerHTML);
    assert.deepEqual(metas, ["Madre, DNI 12.345.678", "DNI 12.345.679"]);
    renderSelector(world.host, { usuario: titular, onSelect: () => {} });
    await flush();
    metas = metaTexts(world.host.innerHTML);
    assert.deepEqual(metas, ["DNI 27.888.999", "Madre, DNI 12.345.678", "DNI 12.345.679"]);
  } finally {
    world.restore();
  }
});

test("vinculoMeta is the one relationship label for every surface, empty for «otro»", async () => {
  const mod = await import("../static/platform/dependents.mjs");
  assert.equal(typeof mod.vinculoMeta, "function");
  assert.equal(mod.vinculoMeta("madre"), "Madre");
  assert.equal(mod.vinculoMeta("pareja"), "Pareja");
  assert.equal(mod.vinculoMeta("hijo"), "Hijo/a");
  assert.equal(mod.vinculoMeta("otro"), "");
  assert.equal(mod.vinculoMeta(""), "");
  assert.equal(mod.vinculoMeta(null), "");
});

/* Review of round 5: a value the list does not know (a legacy row, a value
   another client stored) printed the filler «Persona a cargo» next to the
   name. It says nothing: nothing is printed. */
test("vinculoMeta prints nothing for an unmapped or legacy value", async () => {
  const mod = await import("../static/platform/dependents.mjs");
  for (const v of ["amigo", "tutor legal", "primo", "OTRA", "persona a cargo"]) {
    assert.equal(mod.vinculoMeta(v), "", v);
  }
  assert.equal(mod.vinculoMeta("hija"), "Hijo/a");
  assert.equal(mod.vinculoMeta(" Madre "), "Madre");
  assert.equal(mod.vinculoMeta("tutelada"), "Tutelado/a");
  const world = installDom();
  world.people.push({ ...madre, vinculo: "vecina" });
  try {
    renderCuenta(world.host);
    await flush();
    const metas = metaTexts(world.host.innerHTML);
    assert.match(metas[0], /^DNI 12\.345\.678, \d+ años$/);
    assert.doesNotMatch(world.host.innerHTML, /Persona a cargo<|vecina/);
  } finally {
    world.restore();
  }
});

test("plan still auto-selects a single eligible child on the actual module", () => {
  const svc = { edad: { min: null, max: 15 } };
  const result = plan([hijoA], svc, titular, HOY);
  assert.equal(result.paciente, hijoA);
  assert.equal(result.paso, null);
});
