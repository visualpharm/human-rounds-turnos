// usability-round30-widget.test.mjs — the browser side of usability round 30.
//   J8:  under a Portuguese answer the slot cards said «Otros horarios» and
//        «Sacar turno el …»: the words around the cards now come from the
//        server in the conversation's language (`turnos_textos`), the page's
//        catalog only when the server sent none.
//   J17: the one service of the cards was named twice — in the answer and over
//        the cards; the long search placeholder was cut at 390 px.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const widget = readFileSync(new URL("../static/platform/chat-widget.mjs", import.meta.url), "utf8");
const listing = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
const render = readFileSync(new URL("../app/patient_web/site_listing_render.py", import.meta.url), "utf8");

function between(src, from, to) {
  const a = src.indexOf(from);
  const b = src.indexOf(to, a);
  assert.ok(a !== -1 && b !== -1, "could not find " + from + " … " + to);
  return src.slice(a, b);
}

function helpers(T) {
  const src = between(widget, "function textoDeTurnos(", "function addTurnosEnRespuesta(");
  return new Function("T", src + "\nreturn { textoDeTurnos, servicioYaNombrado };")(T);
}

const pageCatalog = (key, vars, fallback) => "PAGE:" + key;

test("J8: the server's words fill their placeholders", () => {
  const { textoDeTurnos } = helpers(pageCatalog);
  const textos = { centro_horas: "{centro} às {horas}", mas: "Outros horários",
                   aria: "Marcar em {fecha} às {hora}" };
  assert.equal(textoDeTurnos(textos, "centro_horas", "chat.slot_center_times", { centro: "Lakeview" }),
               "Lakeview às {horas}");
  assert.equal(textoDeTurnos(textos, "mas", "chat.more_times", null, "Otros horarios"), "Outros horários");
  assert.equal(textoDeTurnos(textos, "aria", "chat.slot_aria", { fecha: "sexta 4", hora: "09:00" }),
               "Marcar em sexta 4 às 09:00");
});

test("J8: no words from the server — the page's catalog", () => {
  const { textoDeTurnos } = helpers(pageCatalog);
  assert.equal(textoDeTurnos(undefined, "mas", "chat.more_times", null, "Otros horarios"), "PAGE:chat.more_times");
  assert.equal(textoDeTurnos({ mas: "x" }, "y", "chat.slot_join_and", null, " y "), "PAGE:chat.slot_join_and");
});

test("J8: the reply's words reach the cards", () => {
  assert.match(widget, /addTurnosEnRespuesta\(turnos, cuerpo\.mas_horarios_href, cuerpo\.turnos_textos,/);
  const cards = between(widget, "function addTurnosEnRespuesta(", "msgsEl.appendChild(wrap);");
  for (const name of ["centro_horas", "\"y\"", "aria", "mas"]) assert.ok(cards.includes(name), name);
  assert.ok(!/\bT\("chat\.(slot_center_times|slot_join_and|slot_aria|more_times)"/.test(cards),
            "a card word read straight from the page's catalog");
});

test("J17: one service the answer already names is not printed over its cards", () => {
  const { servicioYaNombrado } = helpers(pageCatalog);
  const one = [{ nombre: "Clínica médica" }];
  assert.equal(servicioYaNombrado(one, "Os primeiros horários de clinica medica em Lakeview."), true);
  assert.equal(servicioYaNombrado(one, "Estes são os primeiros horários."), false);
  assert.equal(servicioYaNombrado([{ nombre: "Clínica médica" }, { nombre: "Pediatría" }],
                                  "Clínica médica y Pediatría"), false, "two services keep their names");
  assert.equal(servicioYaNombrado([{ nombre: "" }], "algo"), false);
});

test("J17: a narrow phone gets the short placeholder, on the client and on the server", () => {
  assert.ok(listing.includes('" data-placeholder-short="'), "listing.mjs");
  assert.ok(listing.includes('T("listing.search.placeholder_short", null, "Buscar servicio")'));
  assert.ok(listing.includes('var NARROW_SEARCH = "(max-width:400px)";'));
  assert.ok(render.includes("data-placeholder-short="), "site_listing_render.py");
  assert.ok(render.includes('_t("listing.search.placeholder_short", "Buscar servicio")'));
});

test("J17: the short placeholder follows the width", () => {
  const src = between(listing, "var NARROW_SEARCH", "// ---- logging de búsquedas");
  const attrs = { placeholder: "Servicio, estudio o especialidad", "data-placeholder-short": "Buscar servicio" };
  const inp = {
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
    hasAttribute: (k) => k in attrs,
    setAttribute: (k, v) => { attrs[k] = v; },
  };
  let listener = null;
  const query = { matches: true, addEventListener: (_e, fn) => { listener = fn; } };
  const window = { matchMedia: () => query };
  const document = { querySelectorAll: () => [inp] };
  const placeholderPorAncho = new Function("window", "document", src + "\nreturn placeholderPorAncho;")(window, document);
  placeholderPorAncho(inp);
  assert.equal(attrs.placeholder, "Buscar servicio");
  query.matches = false;
  listener();
  assert.equal(attrs.placeholder, "Servicio, estudio o especialidad");
});

test("J17: the home's own search box (#q) gets the short placeholder too", () => {
  // the round's frame: the cut box of c1 step-01 is the home's #q, not a listing's
  const home = readFileSync(new URL("../templates/index.html", import.meta.url), "utf8");
  const q = home.split("\n").find((l) => l.includes('<input id="q"'));
  assert.ok(q, "the home's search input");
  assert.ok(q.includes("data-placeholder-short=\"{{ t('listing.search.placeholder_short', 'Buscar servicio') }}\""), q);
  // listing.mjs, which the home imports, swaps every box that carries the attribute
  const boot = between(listing, "function boot() {", "if (typeof document !== \"undefined\")");
  assert.ok(boot.includes('querySelectorAll("input[data-placeholder-short]")'), "boot applies to every box");
  const swap = between(listing, "function placeholderPorAncho(inp)", "// ---- logging de búsquedas");
  assert.ok(swap.includes('querySelectorAll("input[data-placeholder-short]")'), "a rotation follows every box");
  assert.ok(!swap.includes("input.lst-search[data-placeholder-short]"));
});

test("J17: a box with its own placeholder keeps it", () => {
  assert.match(listing, /opts\.searchPlaceholder \? "" : '" data-placeholder-short="'/);
  assert.match(render, /"" if o\.get\("searchPlaceholder"\) else '" data-placeholder-short="'/);
});
