import test from "node:test";
import assert from "node:assert/strict";

const styles = new Map();
globalThis.document = {
  readyState: "loading",
  addEventListener() {},
  querySelectorAll() { return []; },
  getElementById(id) { return styles.get(id) || null; },
  createElement(tag) {
    return { tagName: tag.toUpperCase(), id: "", textContent: "" };
  },
  head: {
    appendChild(node) { styles.set(node.id, node); },
  },
};
globalThis.window = {};

const Tiles = await import("../static/platform/tiles.mjs");

function host() {
  const classes = new Set();
  return {
    classList: { add(name) { classes.add(name); } },
    innerHTML: "",
    classes,
  };
}

test("tiles.mjs is the renderer, not a compatibility global", () => {
  assert.equal(window.SanaTiles, undefined);
  assert.equal(typeof Tiles.render, "function");
  assert.equal(typeof Tiles.boot, "function");
});

test("render creates one escaped whole-tile link and injects shared styles once", () => {
  const mount = host();
  Tiles.render(mount, [{
    slug: "riverside-clinic",
    nombre: "CAPS <Norte>",
    direccion: "Av. Bunge & Shaw",
    jtbd: "Atención primaria",
  }]);
  assert.ok(mount.classes.has("tiles-grid"));
  assert.match(mount.innerHTML, /^<a class="tile tile--nophoto" href="\/center\/riverside-clinic">/);
  assert.match(mount.innerHTML, /CAPS &lt;Norte&gt;/);
  assert.match(mount.innerHTML, /Av\. Bunge &amp; Shaw/);
  assert.equal((mount.innerHTML.match(/<a\b/g) || []).length, 1);
  assert.ok(styles.has("tiles-style"));

  const second = host();
  Tiles.render(second, []);
  assert.equal(styles.size, 1);
});

// Demo review 2026-11-15 (P35): a card is ONE link; the address is dark text even
// when a payload still carries a maps_url — no second link inside the card.
test("a tile with an address is one link and its address plain text, even with a map link", () => {
  const mount = host();
  Tiles.render(mount, [{
    slug: "riverside-clinic",
    nombre: "CAPS Norte",
    direccion: "Av. Bunge & Shaw",
    maps_url: "https://www.google.com/maps/search/?api=1&query=Av.%20Bunge",
    jtbd: "Atención primaria",
  }]);
  assert.match(mount.innerHTML, /^<a class="tile tile--nophoto" href="\/center\/riverside-clinic">/);
  assert.match(mount.innerHTML, /<span class="tile-addr">Av\. Bunge &amp; Shaw<\/span>/);
  assert.equal((mount.innerHTML.match(/<a\b/g) || []).length, 1);
  assert.doesNotMatch(mount.innerHTML, /google\.com\/maps/);
});

test("a temporary address keeps its date as its own plain line under the place (demo review 2026-11-15, P23)", () => {
  const mount = host();
  Tiles.render(mount, [{
    slug: "caps-movil",
    nombre: "CAPS Móvil",
    direccion: "Escuela N°6",
    direccion_nota: "Hasta el 30 de noviembre",
  }]);
  assert.match(mount.innerHTML, /<span class="tile-addr">Escuela N°6<\/span><span class="tile-addr">Hasta el 30 de noviembre<\/span>/);
});

test("informational workshop stays non-clickable while its venue remains a link", () => {
  const mount = host();
  Tiles.render(mount, [{
    href: "",
    nombre: "Taller de espalda sana",
    jtbd: "CAPS Ostende",
    jtbd_href: "/center/caps-ostende",
    notas: ["Martes, 10:00"],
  }]);
  assert.match(mount.innerHTML, /^<div class="tile tile--static tile--nophoto">/);
  assert.equal((mount.innerHTML.match(/<a\b/g) || []).length, 1);
  assert.match(mount.innerHTML, /class="tile-lede-a" href="\/center\/caps-ostende"/);
});

// ---- the home's compact list (renderList) --------------------------------

const DIR = "https://www.google.com/maps/dir/?api=1&destination=";
const HOME = [
  { slug: "hospital-pinamar", name: "Hospital de Pinamar", locality: "Pinamar", place: "av. shaw 255", place_main: true, directions_url: DIR + "Av.%20Shaw%20255" },
  { slug: "caps-pinamar", name: "CAPS Pinamar", locality: "Pinamar", place: "intermedanos y calamares", directions_url: DIR + "Intermedanos" },
  { slug: "caps-ostende", name: "CAPS Ostende", locality: "Ostende", place: "misiones y av. del parque", directions_url: DIR + "Misiones" },
  // listed after the hospital in the data, same street address, no area of its own
  { slug: "servicio-de-hemoterapia", name: "Servicio de Hemoterapia", locality: "Pinamar", place: "av. shaw 255", directions_url: DIR + "Av.%20Shaw%20255%2C%20Hospital" },
  { slug: "servicio-de-oncologia-hospital-de-dia", name: "Servicio de Oncología - Hospital de Día", locality: "Pinamar", place: "av. shaw 255", directions_url: DIR + "Av.%20Shaw%20255%2C%20Hospital" },
  { slug: "suelto", name: "Servicio suelto de Algo", locality: "Ostende", place: "calle suelta 1", directions_url: DIR + "Suelta" },
  { slug: "zoonosis", name: "Zoonosis", href: "/zoonosis", locality: "Ostende", place: "boulevard", directions_url: DIR + "Boulevard" },
  { slug: "caps-valeria", name: "CAPS <Valeria> & Mar", locality: "Valeria del Mar", place: "guanca 300", directions_url: DIR + "Guanca" },
  { slug: "caps-movil", name: "CAPS Móvil", locality: "", directions_url: "" },
  { slug: "sin-zona", name: "Centro sin zona", locality: "", place: "calle 1", directions_url: DIR + "Calle1" },
];

test("the list groups by area in order of appearance, the centers without one last and untitled", () => {
  const sections = Tiles.listSections(HOME);
  assert.deepEqual(sections.map((s) => s.title), ["Pinamar", "Ostende", "Valeria del Mar", ""]);
  assert.deepEqual(sections[3].rows.map((r) => r.items[0].slug), ["caps-movil", "sin-zona"]);
});

test("centers at one address share ONE row, the main center first", () => {
  const [pinamar] = Tiles.listSections(HOME);
  assert.equal(pinamar.rows.length, 2);
  assert.deepEqual(pinamar.rows[0].items.map((c) => c.slug), ["hospital-pinamar", "servicio-de-hemoterapia", "servicio-de-oncologia-hospital-de-dia"]);
  const html = Tiles.listHtml(HOME);
  const hospitalRow = html.split('<li class="cl-row">').find((r) => r.includes("Hospital de Pinamar"));
  assert.equal(hospitalRow.split("<a ").length - 1, 3, "one link per center, nothing else");
  assert.match(hospitalRow, /class="cl-name cl-name--main" href="\/center\/hospital-pinamar">Hospital de Pinamar</);
  assert.match(hospitalRow, /class="cl-name cl-name--sub" href="\/center\/servicio-de-hemoterapia">Hemoterapia</);
  assert.ok(hospitalRow.indexOf("Hospital de Pinamar") < hospitalRow.indexOf("Hemoterapia"));
});

test("the services under the hospital lose «Servicio de», the dash becomes a comma and short words glue to the next", () => {
  assert.equal(Tiles.subName("Servicio de Hemoterapia"), "Hemoterapia");
  assert.equal(Tiles.subName("Servicio de Oncología - Hospital de Día"), "Oncología, Hospital de Día");
  assert.equal(Tiles.subName("Servicio de Atención de la Mujer"), "Atención de la Mujer");
  assert.ok(!/\s-\s|^-/.test(Tiles.subName("Servicio de Oncología – Hospital de Día")), "no dangling dash");
  const html = Tiles.listHtml(HOME);
  const hospitalRow = html.split('<li class="cl-row">').find((r) => r.includes("Hospital de Pinamar"));
  assert.match(hospitalRow, /class="cl-name cl-name--sub" href="\/center\/servicio-de-oncologia-hospital-de-dia">Oncología, Hospital de Día</);  // a center alone on its address keeps its name as written
  assert.match(html, />Servicio suelto de Algo</);
});

test("the services sit under the main center, indented, in regular weight and full ink; the zones go two to a row from 1280", () => {
  const css = (Tiles.listHtml(HOME), styles.get("tiles-style").textContent);
  const sub = /\.cl-name--sub\{[^}]*\}/.exec(css)[0];
  assert.match(sub, /font-weight:400/);
  assert.match(sub, /padding:2px 0 2px 18px/);
  assert.ok(!/color:/.test(sub), "ink stays the full --text of .cl-name");
  assert.match(css, /@media\(min-width:1280px\)\{\.cl-grid\{display:grid;grid-template-columns:repeat\(2,minmax\(0,1fr\)\)/);
  const mount = host();
  Tiles.renderList(mount, HOME);
  assert.ok(mount.classes.has("cl-grid"));
});

test("every link of the list leads to our center pages, never to Google Maps (the product owner, 2026-11-19)", () => {
  const html = Tiles.listHtml(HOME);
  const hrefs = [...html.matchAll(/href="([^"]*)"/g)].map((m) => m[1]);
  assert.equal(hrefs.length, HOME.length);
  assert.ok(hrefs.every((h) => h.startsWith("/")), hrefs.join(" "));
  assert.ok(!/google|target=/.test(html));
  // the page's own Zoonosis link wins over /center/<slug>
  assert.match(html, /href="\/zoonosis">Zoonosis</);
  assert.ok(!styles.get("tiles-style").textContent.includes(".cl-go"), "no route button style left");
});

test("the list escapes names", () => {
  const html = Tiles.listHtml(HOME);
  assert.match(html, /CAPS &lt;Valeria&gt; &amp; Mar</);
  const mount = host();
  Tiles.renderList(mount, HOME);
  assert.match(mount.innerHTML, /^<ul class="cl"><li class="cl-h">Pinamar<\/li>/);
});

test("a row without a fixed place but with an address writes it under the name (CAPS Móvil, product owner 2026-11-05); a fixed place never does", () => {
  const list = HOME.map((c) => c.slug === "caps-movil" ? { ...c, address: "Víctor Hugo y Anspach, <hasta> el 30" }
    : c.slug === "caps-pinamar" ? { ...c, address: "Intermédanos y Calamares" } : c);
  const rows = Tiles.listHtml(list).split('<li class="cl-row">').slice(1);
  const movil = rows.find((r) => r.includes("CAPS Móvil"));
  assert.match(movil, /<span class="cl-addr">Víctor Hugo y Anspach, &lt;hasta&gt; el 30<\/span>/);
  assert.ok(movil.indexOf("CAPS Móvil") < movil.indexOf("cl-addr"));
  const caps = rows.find((r) => r.includes(">CAPS Pinamar<"));
  assert.ok(!caps.includes("cl-addr"), "the map already says where it is");
  const off = Tiles.listHtml(list.map((c) => c.slug === "caps-pinamar" ? { ...c, unmapped: true } : c))
    .split('<li class="cl-row">').find((r) => r.includes(">CAPS Pinamar<"));
  assert.match(off, /<span class="cl-addr">Intermédanos y Calamares<\/span>/, "a place with no dot on the map says its address");
  const rule = /\.cl-addr\{[^}]*\}/.exec(styles.get("tiles-style").textContent)[0];
  assert.match(rule, /font-size:var\(--fs-body\)/);
  assert.match(rule, /color:var\(--text\)/);
});

// no-flash 2026-11-19: with scripts on the server's link list is hidden until
// the tiles replace it, so a mosaic that cannot be drawn gives it back.
test("a mosaic without readable data gives the server's list back (tiles-off)", () => {
  const root = new Set();
  const mounts = [
    Object.assign(host(), { querySelector() { return null; } }),
    Object.assign(host(), { querySelector() { return { textContent: "{not json" }; } }),
  ];
  const doc = globalThis.document;
  doc.documentElement = { classList: { add(name) { root.add(name); } } };
  doc.querySelectorAll = () => mounts;
  try {
    Tiles.boot();
  } finally {
    doc.querySelectorAll = () => [];
    delete doc.documentElement;
  }
  assert.deepEqual([...root], ["tiles-off"]);

  root.clear();
  const ok = Object.assign(host(), { querySelector() { return { textContent: '{"centros":[]}' }; } });
  doc.documentElement = { classList: { add(name) { root.add(name); } } };
  doc.querySelectorAll = () => [ok];
  try {
    Tiles.boot();
  } finally {
    doc.querySelectorAll = () => [];
    delete doc.documentElement;
  }
  assert.equal(root.size, 0, "a mosaic that draws keeps the list hidden");
});
