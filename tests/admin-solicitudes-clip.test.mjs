// Solicitudes list, product owner 2026-11-08: an order is an attachment, not a "no
// order" label on every row; no long page by default; approve, reject and
// "keep talking" as the actions; no dividers. Pins each visual rule by its
// selector (a neighbour's conflict
// resolution has silently dropped CSS rules before) and the grouping logic.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

globalThis.SANA_COUNTRY_PHONE = JSON.parse(readFileSync(new URL("../packs/ar/country.json", import.meta.url), "utf8")).phone;
const Sol = await import("../static/platform/admin-solicitudes.mjs");
const Format = await import("../static/platform/format.mjs");
const APP = readFileSync(new URL("../static/root/admin-app.js", import.meta.url), "utf8");

function rule(selector) {
  const at = Sol.css.indexOf(selector + "{");
  assert.ok(at >= 0, "no CSS rule for " + selector);
  return Sol.css.slice(at, Sol.css.indexOf("}", at) + 1);
}

function fnSource(name) {
  const start = APP.indexOf("function " + name + "(");
  assert.ok(start >= 0, name + " not found in admin-app.js");
  return APP.slice(start, APP.indexOf("\n}\n", start) + 3);
}

const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

test("no divider lines between rows, between groups, or between Aprobar and Rechazar", () => {
  assert.doesNotMatch(rule(".sol-row"), /border-bottom|border-top/);
  assert.doesNotMatch(rule(".sol-grp"), /border-bottom|border-top/);
  assert.doesNotMatch(rule(".sol-res-sep"), /border/);
  assert.match(Sol.css, /\.sol-row \+ \.sol-grp\{margin-top:12px;\}/);
});

test("the paperclip is the Icons8 attach icon, drawn by a mask in the text colour", () => {
  const clip = rule(".sol-clip");
  assert.match(clip, /mask:url\(\/static\/icons\/chat-attach-sf-regular\.svg\)/);
  assert.match(clip, /background:var\(--text\)/);
  // the grouped queue drops the reading track from every fixed layout
  assert.match(rule(".sol-q-clip"), /--sol-head:44px/);
  assert.doesNotMatch(Sol.css, /grid-template-columns:44px 140px/);
  // four fixed layouts, three of them again without the Servicio track (.sol-q-sinsvc)
  assert.equal(Sol.css.split("grid-template-columns:var(--sol-head,44px 140px) ").length - 1, 7);
  assert.match(rule(".sol-nm .sol-clip"), /margin-left:8px/);
  // on a phone the date under the name starts where the name starts
  const phone = Sol.css.slice(Sol.css.indexOf("@media (max-width:760px){"));
  assert.match(phone, /\.sol-q-clip \.sol-row>\.sol-cell-cuando\{margin-left:0;\}/);
});

test("under an open request's sheet the page does not scroll", () => {
  const narrow = Sol.css.slice(Sol.css.indexOf("@media (max-width:1200px){"));
  assert.match(narrow, /html:has\(\.sol-det\.card\[data-id\]\),body:has\(\.sol-det\.card\[data-id\]\)\{overflow:hidden;\}/);
});

test("a pending row: paperclip with an order, nothing without one, the reason only when given", () => {
  const cols = Sol.columns().filter((c) => ["veredicto", "paciente", "cuando"].includes(c.key));
  const base = { id: 1, paciente: "Ana Pérez", cuando: "Hoy 10:00", checkbox: true, dot: "" };
  const con = Sol.filaHtml({ ...base, adjunto: true, veredicto: "" }, cols);
  assert.match(con, /class="sol-clip" role="img" aria-label="Con orden adjunta"/);
  assert.doesNotMatch(con, /sol-dot|sol-vd-t/);
  const sin = Sol.filaHtml({ ...base, adjunto: false, veredicto: "" }, cols);
  assert.doesNotMatch(sin, /sol-clip|sol-dot|sol-vd-t|Sin orden/);
  const dudosa = Sol.filaHtml({ ...base, adjunto: true, veredicto: "Dudosa" }, cols);
  assert.match(dudosa, /sol-clip[\s\S]*<span class="sol-vd-t">Dudosa<\/span>/);
  // a resolved row keeps its dot and its state
  const res = Sol.filaHtml({ ...base, adjunto: null, veredicto: "Aprobada", dot: "sol-d-ok", checkbox: false }, cols);
  assert.match(res, /sol-dot sol-d-ok[\s\S]*Aprobada/);
});

test("the grouped pending queue: no reading column, the name by the checkbox, the paperclip after it", () => {
  const cols = Sol.columns().filter((c) => ["veredicto", "paciente"].includes(c.key));
  const filas = [{ id: 1, paciente: "Ana", adjunto: true, veredicto: "", checkbox: true },
    { id: 2, paciente: "Luis", adjunto: false, veredicto: "", checkbox: true }];
  const g = { id: "aprobar", titulo: "Aprobar", total: 2, bulk: null, filas, mas: 0 };
  const on = Sol.queueHtml({ grupos: [g], cols, soloClip: true });
  assert.match(on, /^<div class="sol-queue sol-q-clip">/);
  assert.doesNotMatch(on, /sol-ch-veredicto|sol-cell-veredicto|data-sol-sort="veredicto"/);
  assert.match(on, /style="grid-template-columns:44px minmax\(/);
  assert.match(on, /aria-label="Abrir la solicitud de Ana, Con orden adjunta">Ana<span class="sol-clip" aria-hidden="true"><\/span><\/button>/);
  assert.match(on, /aria-label="Abrir la solicitud de Luis">Luis<\/button>/);
  const off = Sol.queueHtml({ grupos: [g], cols });
  assert.match(off, /^<div class="sol-queue">/);
  assert.match(off, /data-sol-sort="veredicto"/);
  assert.match(off, /sol-cell-veredicto"><span class="sol-clip" role="img"/);
  assert.match(off, />Ana<\/button>/);
});

test("a group lists every row, no load-more inside it; a reason group's button carries the reason", () => {
  const cols = Sol.columns().filter((c) => c.key === "paciente");
  const filas = [];
  for (let i = 0; i < 30; i++) filas.push({ id: i, paciente: "P" + i, checkbox: true });
  const html = Sol.grupoHtml({ id: "rechazar:no_es_una_orden", titulo: "No es una orden", total: 30, bulk: "rechazar",
    bulkLabel: "Rechazar todas", motivo: "no_es_una_orden", filas }, cols);
  assert.match(html, /data-sol-grupo="rechazar" data-sol-motivo="no_es_una_orden"/);
  assert.equal((html.match(/data-sol-row=/g) || []).length, 30);
  assert.doesNotMatch(html, /sol-grp-mas|Cargar/);
  const corto = Sol.grupoHtml({ id: "aprobar", titulo: "Aprobar", total: 1, bulk: "aprobar", bulkLabel: "Aprobar todas",
    filas: [{ id: 1, paciente: "A", checkbox: true }] }, cols);
  assert.doesNotMatch(corto, /data-sol-motivo/);
});

test("on a phone the group's bulk button says the short verb, so the title keeps one line", () => {
  const cols = Sol.columns().filter((c) => c.key === "paciente");
  const html = Sol.grupoHtml({ id: "aprobar", titulo: "Aprobar según sugerencia", total: 1, bulk: "aprobar",
    bulkLabel: "Aprobar todas", bulkCorto: "Aprobar", filas: [{ id: 1, paciente: "A", checkbox: true }] }, cols);
  assert.match(html, /aria-label="Aprobar todas"><span class="sol-grp-bl">Aprobar todas<\/span><span class="sol-grp-bs" aria-hidden="true">Aprobar<\/span><\/button>/);
  assert.match(rule(".sol-grp-bs"), /display:none/);
  const phone = Sol.css.slice(Sol.css.indexOf("@media (max-width:760px){"));
  assert.match(phone, /\.sol-grp-bl\{display:none;\}\.sol-grp-bs\{display:inline;\}/);
  // without a short form the button stays plain text
  const plano = Sol.grupoHtml({ id: "x", titulo: "X", total: 1, bulk: "rechazar", bulkLabel: "Rechazar todas",
    filas: [{ id: 1, paciente: "A", checkbox: true }] }, cols);
  assert.match(plano, /data-sol-grupo="rechazar">Rechazar todas<\/button>/);
  // the queue builds both forms from the catalogue keys the panel already has
  assert.match(fnSource("bulkCortoDe"), /admin\.queue\.solicitudes\.aprobar", null, "Aprobar"/);
  assert.match(APP, /bulkLabel:bulkLabelDe\(bulk\), bulkCorto:bulkCortoDe\(bulk\)/);
});

test("the open request says its contact once: the icons by the name, no separate Contactar", () => {
  // Admin review 2026-11-22: a mail icon by the name and a «Contactar» button
  // under Rechazar were the same contact twice.
  const d = { id: 7, sug: "none", nombre: "Ana", pide: [], aprobarHtml: "<b>A</b>", rechazarHtml: "<b>R</b>",
    contactoHtml: '<a class="cnt-ico-link" href="mailto:ana@example.com"></a>' };
  const html = Sol.detalleHtml(d);
  assert.match(html, /sol-det-top[\s\S]*cnt-ico-link/);
  assert.doesNotMatch(html, /sol-contactar|sol-res-contactar/);
  assert.doesNotMatch(Sol.css, /sol-contactar/);
  assert.doesNotMatch(APP, /function contactarHtml\(/);
});

test("the contact icons by the name open WhatsApp or mail with the request named", () => {
  const ctx = { T: (k, v, f) => f, Format, svcNombre: () => "Cardiología" };
  vm.runInNewContext(fnSource("contactarTexto") + ";this.contactarTexto=contactarTexto;", ctx);
  const texto = ctx.contactarTexto({ nombre: "ANA PÉREZ", servicio_id: "x" });
  assert.equal(texto, "Hola Ana, te escribimos por tu solicitud de turno de Cardiología.");
  const tel = Format.contactoIconoHtml("2254 123456", null, texto);
  assert.match(tel, /href="https:\/\/wa\.me\/\d+\?text=Hola%20Ana%2C%20te%20escribimos%20por%20tu%20solicitud%20de%20turno%20de%20Cardiolog%C3%ADa\."/);
  assert.match(tel, /class="cnt-ico-link" href="tel:/, "the call icon stays a plain call");
  const mail = Format.contactoIconoHtml("ana@example.com", null, texto);
  assert.match(mail, /href="mailto:ana@example\.com\?body=Hola%20Ana/);
  // Without the line the icons are the plain ones every list uses.
  assert.doesNotMatch(Format.contactoIconoHtml("ana@example.com"), /\?body=/);
  assert.match(APP, /Format\.contactoIconoHtml\(s\.contacto, null, contactarTexto\(s\)\)/);
});

test("the default reject reason never contradicts the free time on offer", () => {
  // Admin review 2026-11-22: «Sin turnos por ahora» sat under «Mañana, 08:40».
  // On screen only the AI's reason is pre-selected; the agenda decides the rest.
  const sel = { value: "", dataset: {} };
  const card = { dataset: { id: "1" }, querySelector: (q) => (q === ".motivo-sel" ? sel : null) };
  const ctx = { ALL: [{ id: 1, tiene_orden: false, ai_json: {} }], MOTIVOS_GENERAL: ["No hay turnos disponibles para este servicio por ahora.", "x"],
    String };
  const src = fnSource("suggestMotivo").replace(/const fr = freshness\(s\);/, "const fr = null;")
    + "const MOTIVO_SIN_TURNOS = MOTIVOS_GENERAL[0];" + fnSource("motivoInicial") + fnSource("motivoSegunAgenda")
    + ";this.motivoInicial=motivoInicial;this.motivoSegunAgenda=motivoSegunAgenda;";
  vm.runInNewContext(src, ctx);
  assert.equal(ctx.motivoInicial(ctx.ALL[0]), "", "no reason picked before the agenda answers");
  ctx.motivoSegunAgenda(card, false);
  assert.equal(sel.value, "No hay turnos disponibles para este servicio por ahora.", "no free time: that is the reason");
  ctx.motivoSegunAgenda(card, true);
  assert.equal(sel.value, "", "free time on offer: the operator picks the reason");
  sel.value = "El servicio solicitado no se realiza en este centro.";
  sel.dataset.tocado = "1";
  ctx.motivoSegunAgenda(card, false);
  assert.equal(sel.value, "El servicio solicitado no se realiza en este centro.", "the operator's choice stays");
  // A reason the AI found stays whatever the agenda says.
  sel.dataset = {};
  ctx.ALL[0] = { id: 1, tiene_orden: true, ai_json: { verdict: "ilegible" } };
  sel.value = "La orden no se lee con claridad.";
  ctx.motivoSegunAgenda(card, true);
  assert.equal(sel.value, "La orden no se lee con claridad.");
  assert.match(APP, /motivoSegunAgenda\(card, turnos\.length > 0\);/);
  assert.match(APP, /const motivo0 = motivoInicial\(s\);/);
});

test("the name of an open request takes focus for a screen reader without a ring", () => {
  assert.match(Sol.css, /\.sol-det-n:focus,\.sol-det-n:focus-visible\{outline:none;\}/);
  assert.doesNotMatch(Sol.css, /\.sol-det-n:focus-visible\{outline:2px/);
});

test("Rechazar todas asks first and quotes the reason the patients will read", () => {
  const at = APP.indexOf("const grupoBulk=e.target.closest('[data-sol-grupo]')");
  assert.ok(at >= 0, "group bulk handler not found");
  const handler = APP.slice(at, APP.indexOf("await runBulkSugerencia();", at));
  assert.match(handler, /new Set\(items\.map\(defaultMotivo\)\)/);
  assert.match(handler, /confirmar_grupo_rechazar_motivo", items\.length, \{motivo: motivos\[0\]\}/);
  assert.match(handler, /if\(!confirm\(pregunta\)\) return;/);
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(readFileSync(new URL("../locales/" + lang + "/admin.queue.json", import.meta.url), "utf8"));
    assert.match(cat["admin.queue.solicitudes.confirmar_grupo_rechazar_motivo"], /\{n\}[\s\S]*\{motivo\}/);
    assert.match(cat["admin.queue.solicitudes.confirmar_grupo_rechazar_motivo_one"], /\{motivo\}/);
  }
});

test("pending groups: every row shown, one group per rejection reason", () => {
  const ctx = {
    T: (k, v, f) => f, COLA_SORT: null, SEL_ID: "a8",
    ordenarFilas: (f) => f.slice(),
    bulkLabelDe: (b) => (b ? b + " todas" : ""),
    bulkCortoDe: (b) => b || "",
    COLA_GRUPOS: [{ titulo: "Aprobar según sugerencia" }, { titulo: "Revisar a mano" }]
  };
  vm.runInNewContext(fnSource("gruposPendientes") + ";this.gruposPendientes=gruposPendientes;", ctx);
  const vm1 = (id, sug, clave, lectura) => ({ id, _sug: sug, _clave: clave, _lectura: lectura, veredicto: lectura });
  const vms = [];
  for (let i = 0; i < 9; i++) vms.push(vm1("a" + i, "aprobar", "coincide", "Coincide"));
  vms.push(vm1("n1", "none", "v:dudosa", "Dudosa"));
  vms.push(vm1("r1", "rechazar", "otra_jurisdiccion", "Otra jurisdicción"));
  for (let i = 0; i < 3; i++) vms.push(vm1("e" + i, "rechazar", "no_es_una_orden", "No es una orden"));
  const g = ctx.gruposPendientes(vms);
  // arrays built inside the vm context: compare their content, not their realm
  assert.equal(g.map((x) => x.id).join(), "aprobar,none:v:dudosa,rechazar:no_es_una_orden,rechazar:otra_jurisdiccion");
  assert.equal(g[0].filas.map((r) => r.id).join(), "a0,a1,a2,a3,a4,a5,a6,a7,a8");
  assert.equal(g[0].mas, undefined);
  assert.equal(g[1].titulo, "Revisar a mano: Dudosa");
  assert.equal(g[1].bulk, null);
  assert.equal(g[2].titulo, "No es una orden");
  assert.equal(g[2].motivo, "no_es_una_orden");
  // the paperclip track is too narrow for words: the group names the reason, rows never do
  assert.ok(g.every((x) => x.filas.every((r) => r.veredicto === "")), "the group names the reason; rows do not repeat it");
});

test("Elegir columnas ends the search row as a bare icon, not an outlined button on the title line (A13)", () => {
  // critical review 2026-11-08, A13; product owner 2026-11-09: bare only in the search's own row.
  function el(id) {
    return { id: id || "", innerHTML: "", kids: [], appendChild(c) { this.kids.push(c); return c; }, before(c) { this.prev = c; } };
  }
  // The row is the shared Toolbar: its right end is where every list keeps its tools.
  const row = el("row"), tools = el("tools"), crear = el("adm-crear-turno"), clear = el("f-clear");
  const made = {};
  const $ = (sel) => ({
    ".adm-h1row": row, "#sec-solicitudes .cnt-toolbar-right": tools, "#adm-crear-turno": crear,
    "#f-clear": clear, "#adm-sol-agrupar": made["adm-sol-agrupar"],
  })[sel] || null;
  const document = {
    createElement() {
      return new Proxy(el(), { set(t, k, v) { t[k] = v; if (k === "id") made[v] = t; return true; } });
    },
  };
  const ctx = {
    $, document, FILTER: "pendiente", COLA_AGRUPA: false,
    ALL: [{ estado: "pendiente", s: "a" }, { estado: "pendiente", s: "b" }],
    matchesFilters: () => true, suggestFor: (s) => s.s, esc, T: (k, v, f) => f,
    COLA_GEAR_API: { gearHtml: () => "<GEAR>" },
  };
  vm.runInNewContext(fnSource("colaHeader") + "; colaHeader(2, true);", ctx);
  assert.equal(tools.innerHTML, "<GEAR>", "the chooser is the Toolbar's tool");
  assert.equal(tools.kids.length, 0, "no slot of the screen's own");
  assert.equal(made["adm-sol-gear"], undefined);
  // Demo review 2026-11-29: a two-line header — grouping closes the filter row,
  // and the title line keeps the title and Crear turno only: no box of its own.
  assert.equal(made["adm-sol-tools"], undefined, "nothing written into the title line");
  assert.equal(row.kids.length, 0, "nothing appended to the title line");
  assert.equal(crear.prev && crear.prev.id, undefined, "nothing put before Crear turno");
  assert.doesNotMatch(Sol.css, /#adm-sol-tools|\.adm-sol-tools-r/);
  assert.equal(clear.prev.id, "adm-sol-agrupar", "the slot sits before «Limpiar»");
  assert.match(clear.prev.innerHTML, /^<button[^>]*id="adm-agrupar"/);
  vm.runInNewContext(fnSource("colaHeader") + "; colaHeader(0, false);", ctx);
  assert.equal(tools.innerHTML, "", "no list, no chooser: the empty right end leaves the row");
  assert.doesNotMatch(Sol.css, /#adm-sol-gear/);
  const narrow = Sol.css.slice(Sol.css.indexOf("@media (max-width:1200px){"));
  assert.match(narrow, /#sec-solicitudes \.cnt-toolbar-right\{display:none;\}/);
});

test("Servicio and Centro are as wide as their longest value, the rest goes to Paciente (A10)", () => {
  const cols = Sol.columns().filter((c) => ["paciente", "servicio", "centro"].includes(c.key));
  const lbl = (k) => cols.find((c) => c.key === k).label.length + 1;
  const fila = (id, servicio, centro) => ({ id, paciente: "P" + id, servicio, centro, checkbox: true });
  const grupo = (filas) => ({ id: "aprobar", titulo: "Aprobar", total: filas.length, bulk: null, filas, mas: 0 });
  const vars = (html) => {
    const m = /^<div class="sol-queue[^"]*" style="([^"]*)">/.exec(html);
    assert.ok(m, "the queue carries its content widths");
    return Object.fromEntries(m[1].split(";").map((d) => d.split(":")));
  };
  // the longest value of each column decides, in rem (the 13px header and the
  // 16px rows must resolve the same track, so never `ch`)
  const v = vars(Sol.queueHtml({ grupos: [grupo([
    fila(1, "Ginecología y Obstetricia", "Hospital"),
    fila(2, "Clínica", "Sampleton Hospital, guardia"),
  ])], cols }));
  assert.equal(v["--sol-w-servicio"], Math.round(Math.max(25, lbl("servicio")) * 55) / 100 + "rem");
  assert.equal(v["--sol-w-centro"], Math.round(Math.min(Math.max(27, lbl("centro")), 26) * 55) / 100 + "rem", "capped");
  // short values narrow the track down to the label
  const corto = vars(Sol.queueHtml({ grupos: [grupo([fila(1, "Kine", "CAPS 1"), fila(2, "Kine", "CAPS 2")])], cols }));
  assert.equal(corto["--sol-w-centro"], Math.round(Math.max(6, lbl("centro")) * 55) / 100 + "rem");
  // a very long service is capped too
  const largo = vars(Sol.queueHtml({ grupos: [grupo([fila(1, "x".repeat(80), "A"), fila(2, "y", "B")])], cols }));
  assert.equal(largo["--sol-w-servicio"], Math.round(34 * 55) / 100 + "rem");
  // a folded group draws no row, so its long names do not widen the track
  const plegado = Object.assign(grupo([fila(3, "x".repeat(80), "y".repeat(40))]), { id: "resueltas", colapsado: true });
  const conPlegado = vars(Sol.queueHtml({ grupos: [grupo([fila(1, "Kine", "CAPS 1"), fila(2, "Kine", "CAPS 2")]), plegado], cols }));
  assert.equal(conPlegado["--sol-w-servicio"], Math.round(Math.max(5, lbl("servicio")) * 55) / 100 + "rem");
  assert.equal(conPlegado["--sol-w-centro"], corto["--sol-w-centro"]);
  // rows and header read the same variable, the spare room stays in Paciente
  const html = Sol.queueHtml({ grupos: [grupo([fila(1, "Clínica", "CAPS"), fila(2, "Pediatría", "CAPS 2")])], cols });
  assert.match(html, /grid-template-columns:44px minmax\(120px,1fr\) minmax\(160px,var\(--sol-w-servicio,1\.2fr\)\) minmax\(128px,var\(--sol-w-centro,176px\)\)/);
  assert.doesNotMatch(html, /--sol-w-[a-z]+:[0-9.]+ch/);
  // no content-sized column, no style
  const sin = Sol.queueHtml({ grupos: [grupo([fila(1, "", "")])], cols: cols.filter((c) => c.key === "paciente") });
  assert.match(sin, /^<div class="sol-queue">/);
});

test("a confirmed row without a doctor shows «Sin médico» as a button that names one; with a doctor it is plain text", () => {
  const cols = Sol.columns().filter((c) => c.key === "paciente" || c.key === "medico");
  const sin = Sol.filaHtml({ id: 7, paciente: "P", medico: "Sin médico", medico_sin: true, medico_asignable: true }, cols);
  assert.match(sin, /<button type="button" class="btn btn-quiet sol-sinmed" data-sol-asignar="7">Sin médico<\/button>/);
  const pasado = Sol.filaHtml({ id: 8, paciente: "P", medico: "Sin médico", medico_sin: true, medico_asignable: false }, cols);
  assert.doesNotMatch(pasado, /data-sol-asignar/);
  const con = Sol.filaHtml({ id: 9, paciente: "P", medico: "Ana Gil" }, cols);
  assert.match(con, /sol-cell-medico[^>]*>Ana Gil</);
  assert.doesNotMatch(con, /data-sol-asignar/);
  // the Médico filter offers the same choice and narrows to exactly those rows
  assert.match(APP, /FILTERS\.medico===SIN_MEDICO_VALOR/);
  assert.match(APP, /medicosOpc\.unshift\(\{value: SIN_MEDICO_VALOR/);
  // Aprobadas and Todas draw the Médico column (it used to exist only in Pendientes), and the
  // Médico select shows while an approved turno has no doctor, though it is hidden otherwise.
  assert.match(fnSource("solColUniverso"), /FILTER==='aprobada'\) return \[[^\]]*'centro','medico','turno'/);
  assert.match(fnSource("solColUniverso"), /\/\/ todas|return \['estado','paciente','dni','servicio','centro','medico','turno'\]/);
  assert.match(fnSource("podarFiltros"), /medicoSel\.hidden = !medicoSel\.value && !ALL\.some\(sinMedicoAprobada\)/);
});
