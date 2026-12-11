// Plaquita de la demo (estudio de usabilidad 2026-10-16): «Consola médica» y «Gestión»
// salían pegadas a 360px. Con el HTML real de la banda, en un navegador real, entre dos
// links vecinos de la misma línea hay siempre hueco legible (≥ 12px) y ningún link se
// sale de la pantalla, en los anchos de teléfono y en escritorio.
import { test, hookOptions, openPage } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import path from "node:path";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const banner = (surface) => execFileSync("python3", ["-c", `
import os
os.environ["TURNOS_ENV_FILE"] = "/dev/null"; os.environ["DATABASE_URL"] = ""; os.environ["TURNOS_FAKE_AI"] = "1"
from app.ops import demo_installation
print(demo_installation._banner("${surface}", "es", switchable=True))
`], { cwd: ROOT, encoding: "utf8", env: { ...process.env, TURNOS_ENV_FILE: "/dev/null", DATABASE_URL: "" } });
const BANNERS = { public: banner("public"), admin: banner("admin") };
const html = (surface, font = "") => `<!doctype html><html><head><style>:root{--accent:#874f2e;--panel:#fffdf8;--text:#1a1714;--text-2:#6c6862}body{margin:0${font}}</style></head><body>${BANNERS[surface]}</body></html>`;

// Un Chromium por archivo, un contexto nuevo por ancho (helpers/ceiling.mjs).
let browser;
test.before(async () => { browser = await chromium.launch(); }, hookOptions());
test.after(async () => { await browser?.close(); });

// Cajas del TEXTO de cada link (una por línea), no de la celda: lo que ve la persona.
// El link que en el teléfono muestra su nombre corto (data-demo-short, dibujado por
// ::after) no tiene texto propio visible: ahí la caja es la del link.
const linkBoxes = (page) => page.locator(".demo-installation__links a").evaluateAll((els) => els.map((a) => {
  const range = document.createRange(); range.selectNodeContents(a);
  const box = (r) => ({ l: r.left, r: r.right, t: r.top, b: r.bottom });
  let rects = [...range.getClientRects()].filter((r) => r.width > 0.5 && r.height > 0.5).map(box);
  const short = getComputedStyle(a, "::after").content;
  const shown = short && short !== "none" ? short.replace(/^"|"$/g, "") : "";
  if (!rects.length) rects = [box(a.getBoundingClientRect())];
  return { text: shown || a.textContent.trim(), full: a.textContent.trim(), rects };
}));

for (const surface of ["public", "admin"]) for (const width of [320, 360, 390, 430, 834, 1440]) {
  test(`links de la banda (${surface}) separados a ${width}px`, async () => {
    const page = await openPage(browser, { viewport: { width, height: 800 } });
    try {
      await page.setContent(html(surface));
      const links = await linkBoxes(page);
      assert.equal(links.length, 4);
      for (const link of links) for (const r of link.rects) {
        assert.ok(r.r - r.l > 10, `${link.text} se ve a ${width}px`);
        assert.ok(r.l >= 0 && r.r <= width + 0.5, `${link.text} dentro de la pantalla (${r.l}–${r.r})`);
      }
      for (let i = 0; i < links.length; i++) for (let j = i + 1; j < links.length; j++) {
        for (const a of links[i].rects) for (const b of links[j].rects) {
          const sameLine = Math.min(a.b, b.b) - Math.max(a.t, b.t) > 2;
          if (!sameLine) continue;
          const gap = Math.max(b.l - a.r, a.l - b.r);
          assert.ok(gap >= 12, `${links[i].text} / ${links[j].text}: hueco ${gap.toFixed(1)}px a ${width}px`);
        }
      }
      // El nombre corto del link del médico solo en el teléfono; su nombre completo sigue
      // siendo el texto del link (lo que lee un lector de pantalla).
      assert.equal(links[1].full, "Consola médica");
      assert.equal(links[1].text, width <= 440 ? "Médico" : "Consola médica");
      // «Panel Zoonosis» dice que el link abre el panel de la mesa, no el camino del dueño.
      assert.equal(links[3].full, "Panel Zoonosis");
      assert.equal(links[3].text, width <= 440 ? "Zoonosis" : "Panel Zoonosis");
    } finally { await page.context().close(); }
  });
}

// Revisión de la demo 2026-11-15: en un teléfono la banda es UNA línea — «Demo.» y los
// links en la misma fila, sin la frase de detalle; cada link ≥ 44px de alto. Con el cuarto
// link (Zoonosis, 2026-11-27) la línea se sostiene desde 360px porque el link del médico
// y el de Zoonosis muestran su nombre corto. A 320px «Demo.» no entra junto a los cuatro links: queda solo
// para el lector de pantalla y la línea son los cuatro links, ninguno escondido.
for (const width of [320, 360, 390, 430, 834, 1440]) {
  test(`la banda pública es una línea a ${width}px`, async () => {
    const page = await openPage(browser, { viewport: { width, height: 800 } });
    try {
      await page.setContent(html("public", ";font-family:system-ui"));
      const boxes = await page.locator(".demo-installation__lead, .demo-installation__links a").evaluateAll((els) => els.map((el) => {
        const r = el.getBoundingClientRect(); return { text: el.textContent.trim(), mid: (r.top + r.bottom) / 2, h: r.height };
      }));
      assert.equal(boxes.length, 5);
      const first = width < 375 ? 1 : 0;
      for (const b of boxes.slice(first)) assert.ok(Math.abs(b.mid - boxes[first].mid) < 4, `${b.text} en la línea de «${boxes[first].text}» a ${width}px`);
      const bar = await page.locator(".demo-installation").evaluate((el) => el.getBoundingClientRect().height);
      assert.ok(width > 760 || bar < 60, `la banda es una sola fila a ${width}px (${bar}px de alto)`);
      const lead = await page.locator(".demo-installation__lead").evaluate((el) => {
        const r = el.parentElement.getBoundingClientRect(); return { w: r.width, text: el.textContent.trim() };
      });
      assert.equal(lead.text, "Demo.", "«Demo.» sigue en el documento para el lector de pantalla");
      assert.equal(lead.w > 2, width >= 375, `«Demo.» a la vista desde 375px (${width}px)`);
      if (width <= 760) {
        for (const b of boxes.slice(1)) assert.ok(b.h >= 44, `${b.text}: ${b.h}px de alto a ${width}px`);
        assert.equal(await page.locator(".demo-installation__detail").isVisible(), false);
      }
    } finally { await page.context().close(); }
  });
}

// En el panel la banda del teléfono son dos filas: «Demo.» con el idioma, y los cuatro
// links juntos debajo (antes dos filas de dos, tres filas en total).
for (const width of [360, 390, 430]) {
  test(`los cuatro links del panel comparten una fila a ${width}px`, async () => {
    const page = await openPage(browser, { viewport: { width, height: 800 } });
    try {
      await page.setContent(html("admin", ";font-family:system-ui"));
      const mids = await page.locator(".demo-installation__links a").evaluateAll((els) => els.map((el) => {
        const r = el.getBoundingClientRect(); return (r.top + r.bottom) / 2;
      }));
      assert.equal(mids.length, 4);
      for (const m of mids) assert.ok(Math.abs(m - mids[0]) < 4, `links del panel en una fila a ${width}px`);
    } finally { await page.context().close(); }
  });
}
