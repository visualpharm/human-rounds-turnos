// tests/e2e/lib/visual.mjs -- what the visual-baseline specs share (visual-baseline-public.spec.mjs,
// visual-baseline-panel.spec.mjs): the settling of a page, the freezing of what the clock decides,
// the screenshot comparison and the ratchet over the ui-design-polish layout rules.
//
// Reference screenshots live in tests/visual/baselines/<screen>-<width>.png (playwright.config.mjs:
// snapshotPathTemplate). They are compared with a small tolerance; a failing diff leaves
// <name>-expected.png, -actual.png and -diff.png in the run's output folder (PW_OUTPUT_DIR, default
// test-results/) and in the HTML report. The skill's two scripts (ui-layout-check, ui-repeat-check)
// run over the same screens; what they find is compared with tests/visual/rules-known.json.
// VISUAL_UPDATE=1 (profile e2e-visual-update-asgi) rewrites baselines and that list: the only way.
import { execFile } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { promisify } from "node:util";
import { expect } from "@playwright/test";
import { ROOT } from "./harness.mjs";

const run = promisify(execFile);

export const UPDATE = process.env.VISUAL_UPDATE === "1";
export const WIDTHS = [390, 1440];
export const HEIGHT = { 390: 844, 1440: 900 };
export const KNOWN_FILE = path.join(ROOT, "tests", "visual", "rules-known.json");

const SKILL_CHECKS = path.join(process.env.HOME || "", ".claude", "scaffolding", "checks");
const LAYOUT_CHECK = process.env.VISUAL_LAYOUT_CHECK || path.join(SKILL_CHECKS, "ui-layout-check.mjs");
const REPEAT_CHECK = process.env.VISUAL_REPEAT_CHECK || path.join(SKILL_CHECKS, "ui-repeat-check.mjs");

// The instant every visual spec lives at, server and browser alike. 2026-11-17 is a Tuesday: the
// synthetic agendas have hours on every day around it.
export const CLOCK_AT = "2026-11-17T08:00:00-03:00";

/** Pins the browser's clock to CLOCK_AT (the app's own clock is pinned by `appOptions.clockAt`). Call in beforeEach. */
export async function pinBrowserClock(page) {
  await page.clock.setFixedTime(new Date(CLOCK_AT));
}

/** A message when the skill's two layout scripts are not on this machine (a CI container has no ~/.claude), else "". */
export function rulesHelpersMissing() {
  const missing = [LAYOUT_CHECK, REPEAT_CHECK].filter((file) => !fs.existsSync(file));
  return missing.length ? `layout-rule helper scripts not found (${missing.join(", ")}); set VISUAL_LAYOUT_CHECK / VISUAL_REPEAT_CHECK or run on a machine with the ui-design-polish checks` : "";
}

/** Waits until the page stopped changing: network idle, the awaited element, fonts, a steady DOM. */
export async function settle(page, ready) {
  await page.waitForLoadState("networkidle", { timeout: 2_000 }).catch(() => {});
  if (ready) await page.locator(ready).first().waitFor({ state: "visible", timeout: 15_000 }).catch(() => {});
  await page.evaluate(() => document.fonts.ready);
  let previous = -1;
  await expect.poll(async () => {
    const size = await page.evaluate(() => document.body.innerHTML.length);
    const steady = size === previous;
    previous = size;
    return steady;
  }, { timeout: 8000, intervals: [250, 300, 400] }).toBe(true).catch(() => {});
}

/** Rewrites what the clock decides (dates, hours, ages) to fixed text; the layout stays. */
export async function freezeVolatile(page) {
  await page.evaluate(() => {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n);
    for (const node of nodes) {
      if (node.parentElement?.closest("script,style")) continue;
      // A text with two or more weekday names is a schedule ("Lunes a viernes", "Mar y jue"): the day
      // names and their ORDER are the content, so the bare-weekday rewrites leave it alone.
      const isSchedule = (node.textContent.match(/\b(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo|lun|mar|mi[eé]|jue|vie|s[aá]b|dom)\b/gi) || []).length > 1;
      const dated = node.textContent
        .replace(/\b\d{1,2}:\d{2}\b/g, "10:00")
        .replace(/\b\d{4}-\d{2}-\d{2}\b/g, "2026-11-17")
        .replace(/\b\d{1,2}\/\d{1,2}(\/\d{2,4})?\b/g, "17/11")
        .replace(/\b\d{1,2} de (enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|octubre|noviembre|diciembre)( de \d{4})?/gi, "17 de noviembre")
        .replace(/\b(lun|mar|mi[eé]|jue|vie|s[aá]b|dom)\.? \d{1,2} (ene|feb|mar|abr|may|jun|jul|ago|sep|oct|nov|dic)\b/gi, "mar 17 nov")
        .replace(/\b(Hoy|Mañana|Ayer)(?=, )/g, "Hoy");
      const days = isSchedule ? dated : dated
        .replace(/\b(lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)\b/gi, (w) => (w[0] === w[0].toUpperCase() ? "Martes" : "martes"))
        .replace(/\b(lun|mar|mi[eé]|jue|vie|s[aá]b|dom)\.?(?=\s|,|$)/gi, "mar");
      node.textContent = days
        .replace(/\bhace \d+ (min|minutos|horas|h|d[ií]as)\b/gi, "hace 5 min")
        .replace(/\bdentro de \d+ (min|minutos|horas|h|d[ií]as)\b/gi, "dentro de 5 min");
    }
  });
}

/** One screen, one width: settle, optional steps, freeze, compare with the committed picture. */
export async function shoot(page, screen, width, { volatile = false } = {}) {
  await settle(page, screen.ready);
  if (screen.after) { await screen.after(page); await settle(page); }
  if (volatile) await freezeVolatile(page);
  await page.addStyleTag({ content: "*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}" });
  await expect(page).toHaveScreenshot(`${screen.name}-${width}.png`, {
    fullPage: false, animations: "disabled", caret: "hide", scale: "css",
    maxDiffPixelRatio: 0.002, threshold: 0.15,
  });
}

function keyOf(item) {
  // The row's own words «…» are left out of the key: a copy edit must not turn a known finding into a new one.
  const where = (item.el || item.where || "").replace(/«[^»]*»/g, "«»");
  // The quoted label and the width it "needs" are the words of the day ("Hoy, 12:15" vs "Mañana, 12:00"), not the rule.
  const detail = (item.detail || item.text || "").replace(/label "[^"]*"/g, 'label "…"').replace(/needs ~\d+px/g, "needs ~Npx");
  return [item.path, item.width, item.type, where, detail].join(" | ");
}

/** The skill's layout and repeat checks over `screens` (sev >= 2), as plain findings. */
export async function runRules(app, screens, storageFile, label) {
  const env = { ...process.env, NODE_PATH: path.join(ROOT, "node_modules") };
  const urls = screens.map((s) => app.baseUrl + s.path).join(",");
  const common = ["--viewports", WIDTHS.join(","), ...(storageFile ? ["--storage", storageFile] : [])];
  const dir = path.join(ROOT, process.env.PW_OUTPUT_DIR || "test-results");
  fs.mkdirSync(dir, { recursive: true });
  const out = [];
  const layoutJson = path.join(dir, `rules-layout-${label}.json`);
  // The exit code is the check's own (1 on a severity-3 finding); the JSON it writes is what is read.
  await run("node", [LAYOUT_CHECK, "--url", urls, ...common, "--out", layoutJson],
    { env, maxBuffer: 16 << 20, timeout: 240_000 }).catch((e) => e);
  const layout = JSON.parse(fs.readFileSync(layoutJson, "utf8"));
  for (const page of layout.pages) {
    const route = new URL(page.url).pathname;
    if (page.error) { out.push({ path: route, width: page.width, type: "check-error", detail: page.error }); continue; }
    for (const f of page.findings) if (f.severity >= 2) out.push({ path: route, width: page.width, type: f.type, el: f.el, detail: f.detail });
  }
  const repeatJson = path.join(dir, `rules-repeat-${label}.json`);
  await run("node", [REPEAT_CHECK, "--url", urls, ...common, "--out", repeatJson],
    { env, maxBuffer: 16 << 20, timeout: 240_000 }).catch((e) => e);
  for (const f of JSON.parse(fs.readFileSync(repeatJson, "utf8"))) {
    if (f.sev >= 2) out.push({ path: new URL(f.url).pathname, width: f.width, type: f.kind, where: f.where, text: f.text });
  }
  return out;
}

/** The ratchet: findings of `label` against the committed list; in update mode the list is rewritten. */
export function ratchet(label, found) {
  const keys = [...new Set(found.map(keyOf))].sort();
  const all = fs.existsSync(KNOWN_FILE) ? JSON.parse(fs.readFileSync(KNOWN_FILE, "utf8")) : {};
  if (UPDATE) {
    fs.mkdirSync(path.dirname(KNOWN_FILE), { recursive: true });
    fs.writeFileSync(KNOWN_FILE, JSON.stringify({ ...all, [label]: keys }, null, 2) + "\n");
    return;
  }
  const known = new Set(all[label] || []);
  const fresh = keys.filter((k) => !known.has(k));
  expect(fresh, `layout rules broken on the ${label} screens (not in tests/visual/rules-known.json):\n` + fresh.join("\n")).toEqual([]);
}
