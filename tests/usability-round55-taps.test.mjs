// Usability round 55, J1 (2026-12-08): every chip owns its own tap box.
//
// The home's example chips were inline links whose 44px tap area was vertical
// padding over a 22px line: once the row wrapped, each chip's box covered the
// words of the row above. At 390px «Karam» covered «Odontología»; at 360px a tap
// on «Pediatría» opened «Antitetánica». The same trick, a tap box taller than the
// row it sits in, was checked on every chip and pill row of the patient site and
// the panel; the two others that let one box cover another are pinned here too:
// the contact icon pairs of a phone card (format.mjs) and the remove buttons of
// the consultation's own diagnoses, studies and referrals (admin-consult.mjs).
//
// Real CSS (templates/index.html's own <style>, human-rounds.css + tokens.css,
// the modules' injected sheets) and the home's real click handler; synthetic
// chips and data, no server.
import { test, hookOptions, openPage } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chromium } from "playwright";

const root = new URL("../", import.meta.url);
const read = (p) => readFileSync(new URL(p, root), "utf8");

let browser;
test.before(async () => { browser = await chromium.launch({ headless: true }); }, hookOptions());
test.after(async () => { await browser?.close(); });

const PHONE = (width) => ({ viewport: { width, height: 800 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });

// ---- the home page's chips ------------------------------------------------

const home = read("templates/index.html");
// The page's own <style> (the one that holds .ejemplos), without its Jinja lines.
const homeStyle = home.match(/<style>([\s\S]*?\.ejemplos\{[\s\S]*?)<\/style>/)[1]
  .split("\n").filter((line) => !/\{%|\{\{/.test(line)).join("\n");
// The examples' markup exactly as the template writes it, with the label and
// the chips filled the way site_identity.search_examples_html() does.
function chipsHtml(terms) {
  return terms.map((t) => `<a href="/?q=${encodeURIComponent(t)}">${t}</a>`).join("\n    ");
}
function examplesHtml(terms) {
  const p = home.match(/<p class="ejemplos" id="ejemplos">[\s\S]*?<\/p>/)[0];
  return p.replace(/\{\{ t\('home\.examples\.label', '([^']*)'\) \}\}/, "$1")
    .replace("{{ sitio('search_examples_html') }}", chipsHtml(terms));
}
// The real click handler of the examples (fills the field, runs the query).
const handler = home.match(/var homeExamples = document\.getElementById\("ejemplos"\);[\s\S]*?\n\}\);/)[0];

// The demo's chips the round 55 runner tapped (c6), and a longer row.
const DEMO = ["Pediatría", "Odontología", "Ecografía", "Antitetánica", "Lakeview", "Karam"];
const LONG = DEMO.concat(["Cardiología", "Vacunación", "Sampleton", "Laboratorio", "Kinesiología"]);

// The examples' rules as they were before round 55 (6684a5196): inline links
// whose 44px tap area was vertical padding. Laid over the page's own style, they
// give the old layout in the same browser and the same font, so the gaps below
// are compared with it, never with pixel values of one machine's font.
const BEFORE_ROUND_55 = `
  .ejemplos{margin:0 2px var(--home-gap-l);display:block;}
  #resultados[style*="display:none"]+.ejemplos{margin-top:-4px;}
  .ejemplos>span{margin-right:var(--home-gap-s);}
  .ejemplos a{display:inline;min-height:0;padding:11px 0;margin-right:var(--home-gap-s);}`;

// The two distances the owner placed (2026-12-02): the first row's words under
// the search field, and the section after the chips from the last row's words.
async function homeGaps(page) {
  const chips = await chipBoxes(page, "#ejemplos a");
  const field = await page.locator(".searchbar").boundingBox();
  const after = await page.locator("#after").boundingBox();
  return {
    under: Math.min(...chips.map((c) => c.words.top)) - (field.y + field.height),
    after: after.y - Math.max(...chips.map((c) => c.words.bottom)),
  };
}

async function homePage(t, width, terms, extraStyle = "") {
  const page = await openPage(browser, PHONE(width));
  t.after(() => page.context().close());
  const css = { "/static/human-rounds.css": read("static/root/human-rounds.css"), "/static/tokens.css": read("static/root/tokens.css") };
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/") return route.fulfill({ contentType: "text/html", body:
      `<!doctype html><html lang="es" data-theme="humanrounds"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/static/human-rounds.css"><style>${homeStyle}${extraStyle}</style></head>
      <body><main class="wrap"><div class="searchbar"><input id="q" type="search" aria-label="Buscar"></div>
      <div id="resultados" style="display:none;"></div>
      ${examplesHtml(terms)}
      <p id="after">Más buscadas</p></main>
      <script>var homeQuery=document.getElementById("q");window.searched=[];
      function queryChanged(){window.searched.push(homeQuery.value);}
      ${handler}</script></body></html>` });
    if (Object.hasOwn(css, path)) return route.fulfill({ contentType: "text/css", body: css[path] });
    return route.fulfill({ status: 404, body: "" });
  });
  await page.goto("https://home.test/");
  await page.evaluate(() => document.fonts.ready);
  return page;
}

// Every chip's tap box, and the box of its visible words.
async function chipBoxes(page, selector) {
  return page.evaluate((selector) => [...document.querySelectorAll(selector)].map((a) => {
    const box = a.getBoundingClientRect();
    const range = document.createRange();
    range.selectNodeContents(a);
    const words = range.getBoundingClientRect();
    return { name: a.textContent.trim() || a.getAttribute("aria-label"),
      box: { left: box.left, top: box.top, right: box.right, bottom: box.bottom },
      words: { left: words.left, top: words.top, right: words.right, bottom: words.bottom } };
  }), selector);
}

const overlap = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 0.5
  && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 0.5;

function assertNoOverlap(chips, what) {
  for (let i = 0; i < chips.length; i++) {
    for (let j = i + 1; j < chips.length; j++) {
      assert.ok(!overlap(chips[i].box, chips[j].box),
        `${what}: the tap box of «${chips[i].name}» ${JSON.stringify(chips[i].box)} overlaps «${chips[j].name}» ${JSON.stringify(chips[j].box)}`);
    }
  }
}

for (const width of [360, 390]) {
  for (const [label, terms] of [["demo chips", DEMO], ["a longer row", LONG]]) {
    test(`J1 home ${width}px, ${label}: each chip owns a 44px tap box and a tap on its words opens its own search`, async (t) => {
      const page = await homePage(t, width, terms);
      const chips = await chipBoxes(page, "#ejemplos a");
      assert.equal(chips.length, terms.length);
      const rows = new Set(chips.map((c) => Math.round(c.words.top)));
      assert.ok(rows.size >= 2, `the row must wrap at ${width}px to test anything (rows ${[...rows]})`);
      assertNoOverlap(chips, `home ${width}px`);
      for (const c of chips) {
        assert.ok(c.box.bottom - c.box.top >= 44 - 0.5, `«${c.name}» keeps a 44px tap box (${c.box.bottom - c.box.top})`);
      }
      // A tap anywhere on the visible words (centre, and 2px inside the top and
      // bottom of the line) reaches that chip, and its centre opens its search.
      for (const c of chips) {
        const x = (c.words.left + c.words.right) / 2;
        for (const y of [(c.words.top + c.words.bottom) / 2, c.words.top + 2, c.words.bottom - 2]) {
          const hit = await page.evaluate(([x, y]) => {
            const a = document.elementFromPoint(x, y)?.closest("a");
            return a ? a.textContent.trim() : null;
          }, [x, y]);
          assert.equal(hit, c.name, `a tap at (${x.toFixed(1)}, ${y.toFixed(1)}) on «${c.name}» reached «${hit}»`);
        }
        await page.touchscreen.tap(x, (c.words.top + c.words.bottom) / 2);
        assert.equal(await page.evaluate(() => window.searched[window.searched.length - 1]), c.name);
      }
      // The first row's words keep their place under the field, and the
      // section after the chips keeps its 40px from the last row's words.
      const field = await page.locator(".searchbar").boundingBox();
      const fieldBottom = field.y + field.height;
      const first = Math.min(...chips.map((c) => c.box.top));
      // No chip's tap box reaches into the search field above it (before: 1px in)...
      assert.ok(first >= fieldBottom - 0.5, `the chips' tap boxes start under the field, not inside it (${first - fieldBottom})`);
      // ...the words stay where the owner placed them (2026-12-02), one block
      // with the field (at most 3.5px lower than before), and what follows keeps
      // its distance from the last row's words. Both against the old layout in
      // this same browser and font, so another machine's font metrics move both.
      const now = await homeGaps(page);
      const before = await homeGaps(await homePage(t, width, terms, BEFORE_ROUND_55));
      assert.ok(now.under - before.under >= -1 && now.under - before.under <= 3.5,
        `the first row's words sit ${now.under.toFixed(1)}px under the field, before ${before.under.toFixed(1)}px`);
      assert.ok(Math.abs(now.after - before.after) <= 1,
        `the gap after the last row's words is ${now.after.toFixed(1)}px, before ${before.after.toFixed(1)}px`);
    });
  }
}

// ---- the panel's contact icon pairs on a phone card ------------------------

test("J1 panel: the two contact pairs of a phone card do not share a tap box", async (t) => {
  const page = await openPage(browser, PHONE(390));
  t.after(() => page.context().close());
  const countryPhone = JSON.parse(read("packs/ar/country.json")).phone;
  const modules = { "/static/platform/format.mjs": read("static/platform/format.mjs"), "/static/platform/i18n.mjs": read("static/platform/i18n.mjs") };
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/") return route.fulfill({ contentType: "text/html", body:
      `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/static/human-rounds.css">
      <script>window.SANA_COUNTRY_PHONE=${JSON.stringify(countryPhone)};window.SANA_I18N={lang:"es",catalog:{}};</script></head>
      <body><table class="cnt-table tbl-cards"><tbody><tr><td id="cell"></td></tr></tbody></table>
      <script type="module">import F from "/static/platform/format.mjs";
      document.getElementById("cell").innerHTML = F.contactoQuienHtml({ contacto: "2254402237", contacto_de: "solicitud",
        contacto_cuenta: "2254551122", contacto_cuenta_de: "paciente" });
      window.ready = true;</script></body></html>` });
    if (path === "/static/human-rounds.css") return route.fulfill({ contentType: "text/css", body: read("static/root/human-rounds.css") });
    if (path === "/static/tokens.css") return route.fulfill({ contentType: "text/css", body: read("static/root/tokens.css") });
    if (Object.hasOwn(modules, path)) return route.fulfill({ contentType: "text/javascript", body: modules[path] });
    return route.fulfill({ status: 404, body: "" });
  });
  await page.goto("https://panel.test/");
  await page.waitForFunction(() => window.ready);
  assert.equal(await page.locator(".cnt-par").count(), 2);
  const icons = await chipBoxes(page, ".cnt-par a");
  assert.equal(icons.length, 4, "a phone and a WhatsApp icon per pair");
  for (const c of icons) assert.ok(c.box.bottom - c.box.top >= 44 - 0.5, "44px on a phone");
  // Within a pair the WhatsApp box tucks under the phone's on purpose (8px,
  // admin review 2026-11-22): both open the same number. Across pairs, never.
  const pairs = await page.evaluate(() => [...document.querySelectorAll(".cnt-par")].map((p, i) =>
    [...p.querySelectorAll("a")].map(() => i)).flat());
  for (let i = 0; i < icons.length; i++) {
    for (let j = i + 1; j < icons.length; j++) {
      if (pairs[i] === pairs[j]) continue;
      assert.ok(!overlap(icons[i].box, icons[j].box),
        `the tap box of pair ${pairs[i] + 1}'s ${icons[i].name} ${JSON.stringify(icons[i].box)} overlaps pair ${pairs[j] + 1}'s ${icons[j].name} ${JSON.stringify(icons[j].box)}`);
    }
  }
});

// ---- the consultation's own diagnoses: their remove buttons ----------------

test("J1 panel: the remove buttons of the consultation's own diagnoses do not share a tap box", async (t) => {
  const page = await openPage(browser, PHONE(390));
  t.after(() => page.context().close());
  const consultation = { id: "fixture-A", nombre: "Fixture Alpha", dni: "synthetic", status: "done",
    analyzed_at: "2026-01-01", mensajes: [], differential: [], suggested_exams: [], perfil: {},
    catalogos: { diagnosticos: [{ id: "other", label: "Other diagnosis" }], estudios: [], medicamentos: [], frecuencias: [] } };
  const dependencies = {
    "platform/dates.mjs": "export const relativo=()=>'Formatted analysis time';",
    "platform/i18n.mjs": read("static/platform/i18n.mjs"),
    "platform/admin-session.mjs": "export const confirmar=()=>Promise.resolve(false);",
    "platform/admin-patient-summary.mjs": "export function mount(host){host.textContent='Synthetic summary';}",
    "platform/admin-filter-controls.mjs": read("static/platform/admin-filter-controls.mjs"),
    "platform/format.mjs": read("static/platform/format.mjs"),
  };
  const countryPhone = JSON.parse(read("packs/ar/country.json")).phone;
  const manifest = Object.fromEntries(Object.keys(dependencies).map((name) => [name, "/static/" + name]));
  await page.route("**/*", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/admin/consult") return route.fulfill({ contentType: "text/html", body:
      `<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <link rel="stylesheet" href="/static/human-rounds.css"></head><body><section id="sec-consulta"></section>
      <p id="consult-status" role="status" hidden></p>
      <script>window.SANA_COUNTRY_PHONE=${JSON.stringify(countryPhone)};window.SANA_STATIC=${JSON.stringify(manifest)};window.SANA_I18N={lang:"es",catalog:{}};</script>
      <script type="module">import {mount} from '/native.mjs';window.owner=mount(document.getElementById('sec-consulta'));</script></body></html>` });
    if (path === "/native.mjs") return route.fulfill({ contentType: "text/javascript", body: read("app/modules/intake/admin-consult.mjs") });
    if (path === "/static/human-rounds.css") return route.fulfill({ contentType: "text/css", body: read("static/root/human-rounds.css") });
    if (path === "/static/tokens.css") return route.fulfill({ contentType: "text/css", body: read("static/root/tokens.css") });
    const name = path.replace(/^\/static\//, "");
    if (Object.hasOwn(dependencies, name)) return route.fulfill({ contentType: "text/javascript", body: dependencies[name] });
    if (path === "/api/admin/intake/consult/fixture-A") return route.fulfill({ json: consultation });
    return route.fulfill({ status: 404, body: "" });
  });
  await page.goto("https://consultation.test/admin/consult?interview=fixture-A");
  await page.waitForFunction(() => !!window.owner);
  await page.evaluate(() => window.owner.ready);
  // Short ones share a line, a long one is a full-width row (.cst-chip--fila).
  for (const dx of ["Gripe", "Asma", "Otitis", "Rinitis", "Diabetes mellitus tipo 2 sin complicaciones", "Hipertensión arterial esencial primaria", "Anemia"]) {
    await page.locator("#cst-dx-custom-input").fill(dx);
    await page.locator("#cst-dx-custom-input").press("Enter");
  }
  const xs = await chipBoxes(page, "#cst-dx-custom .cst-chip-x");
  assert.equal(xs.length, 7);
  const rows = new Set(xs.map((c) => Math.round(c.box.top)));
  assert.ok(rows.size >= 3, `the chips must stack to test anything (rows ${[...rows]})`);
  for (const c of xs) assert.ok(c.box.bottom - c.box.top >= 44 - 0.5, "the shared close keeps its 44px");
  assertNoOverlap(xs, "consultation diagnoses");
});
