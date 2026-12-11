// Usability round 50, J4: a centre's own page under a search.
// «sangre» on the hospital's page left Guardia, Laboratorio and Urología, none
// of them at another venue, under a «Centro» column with no value in any row
// (the column is there for the one Oncología row at another venue). And
// «donar» left the doctors' title «Médicos y profesionales» standing over
// «En este centro no encontramos «donar»». A context column with no value in
// any shown row is not drawn, and a list with no row under a query shows no
// title, however the query arrived (typed, or on the first draw).
import { test, ceil, hookOptions } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { chromium } from "playwright";
import * as L from "../static/platform/listing.mjs";

const SVC = [
  { nombre: "Guardia", href: "/service/g", area: "Clínica", lugar: "" },
  { nombre: "Laboratorio", href: "/service/l", area: "Diagnóstico", lugar: "" },
  { nombre: "Oncología", href: "/service/o", area: "Otras", lugar: "Hospital de Día" },
];

test("a context column with no value in any shown row is not drawn", () => {
  const cols = L.expandCols(["servicio", "area", "lugar"]);
  const lugar = cols.findIndex((c) => c.key === "lugar");
  // the whole page: Oncología names its venue, the column stays
  assert.ok(!L.colapso(cols, SVC, SVC, false).skip[lugar]);
  // a search that leaves only rows at the centre itself: no empty column
  assert.ok(L.colapso(cols, SVC.slice(0, 2), SVC, false).skip[lugar]);
  // a section keeps its columns, as before
  assert.ok(!L.colapso(cols, SVC.slice(0, 2), SVC, true).skip[lugar]);
});

const root = new URL("../", import.meta.url);
const modules = new Map(readdirSync(new URL("static/platform/", root))
  .filter((name) => name.endsWith(".mjs"))
  .map((name) => ["/static/platform/" + name,
    readFileSync(new URL("static/platform/" + name, root), "utf8")]));
const manifest = Object.fromEntries([...modules.keys()].map((p) => [p.slice("/static/".length), p]));
const HTML = `<!doctype html><html lang="es"><head><meta charset="utf-8">
  <script>window.SANA_STATIC=${JSON.stringify(manifest)};window.SANA_I18N={lang:'es',catalog:{}};</script>
  </head><body><div class="lst-pair"><div id="med"></div><div id="svc"></div></div></body></html>`;

let browser;
test.before(async () => { browser = await chromium.launch(); }, hookOptions());
test.after(async () => { await browser?.close(); });

async function centrePage(query) {
  const context = await browser.newContext({ locale: "es-AR" });
  try {
    const page = await context.newPage();
    ceil(page);
    const errores = [];
    page.on("pageerror", (e) => errores.push(e.message));
    await page.route("**/*", (route) => {
      const path = new URL(route.request().url()).pathname;
      if (modules.has(path)) return route.fulfill({ contentType: "text/javascript", body: modules.get(path) });
      if (path === "/") return route.fulfill({ contentType: "text/html", body: HTML });
      return route.fulfill({ status: 404, body: "fuera del fixture" });
    });
    await page.goto("https://centre.test/");
    await page.evaluate(async (svc) => {
      const L = await import("/static/platform/listing.mjs");
      L.render(document.getElementById("med"), {
        cols: ["medico", "especialidad"],
        rows: [{ nombre: "Ana Example", href: "/doctor/a", especialidad: "Pediatría" }],
        options: { title: "Médicos y profesionales", search: true, searchGroup: "centro",
                   groupLead: true, searchAllHref: "/", sort: false },
      });
      L.render(document.getElementById("svc"), {
        cols: ["servicio", "area", "lugar"],
        rows: svc,
        options: { title: "Servicios", search: false, searchGroup: "centro", sort: false },
      });
    }, SVC);
    await page.fill("#med .lst-search", query);
    const out = await page.evaluate(() => {
      const shown = (el) => !!el && !el.hidden && el.offsetParent !== null;
      const h = document.querySelector("#med .lst-h");
      return {
        doctorsTitle: shown(h),
        empty: (document.querySelector("#med .lst-empty") || {}).textContent || "",
        heads: [...document.querySelectorAll("#svc thead th")].map((th) => th.textContent.trim()),
        rows: [...document.querySelectorAll("#svc tbody tr")].map((tr) => tr.textContent.trim()),
      };
    });
    assert.deepEqual(errores, []);
    return out;
  } finally {
    await context.close();
  }
}

test("a search that finds no doctor hides the doctors' title, no empty Centro column", async () => {
  const r = await centrePage("guardia");
  assert.equal(r.doctorsTitle, false, "no «Médicos y profesionales» over nothing");
  assert.equal(r.rows.length, 1);
  assert.ok(!r.heads.includes("Centro"), `heads: ${r.heads}`);
});

test("a search that finds nothing says so without the doctors' title", async () => {
  const r = await centrePage("donar");
  assert.equal(r.doctorsTitle, false);
  assert.match(r.empty, /En este centro no encontramos «donar»/);
});

test("a search that finds a doctor keeps the title", async () => {
  const r = await centrePage("ana");
  assert.equal(r.doctorsTitle, true);
});
