/* usability-round56-day-head.test.mjs — usability round 56, J6 (c1).

   On «Elegí el nuevo día y horario» (and the first booking's hour step: the
   same renderSlots grid) a day with many hours ran past the screen: its date
   heading scrolled off while the 4-column grid went on, and the patient saw
   bare hours (13:20 … 17:00) with no day. Each day's heading now stays under
   the site's sticky header while its own hours scroll, and leaves with them.

   In a real Chromium, with service.mjs's own rules for the day block: scrolled
   into a day's hours, the heading sits right under the header and covers the
   hours passing under it; at rest the grid stands where it always stood (the
   server skeleton of site_shell.py mirrors those sizes).

   Run:  node --test tests/usability-round56-day-head.test.mjs   (from the root) */
import { test, hookOptions, openPage } from "./helpers/ceiling.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const SRC = readFileSync(new URL("../app/modules/turnos/service.mjs", import.meta.url), "utf8");

// One CSS rule of service.mjs's style string, exactly as shipped.
function rule(selector) {
  const at = SRC.indexOf('"' + selector + "{");
  assert.ok(at >= 0, `${selector} is in service.mjs`);
  // a rule may span several "…" + "…" literals: read them until its "}"
  let out = "", i = at;
  while (!out.endsWith("}")) {
    const end = SRC.indexOf('"', i + 1);
    out += SRC.slice(i + 1, end);
    i = SRC.indexOf('"', end + 1);
  }
  return out;
}
const NAV = 69;
const RULES = [".wz-day", ".wz-day-head", ".wz-day-h"].map(rule).join("\n");
// the rule before round 56, for the at-rest geometry
const BEFORE = ".wz-day{margin-top:10px;}\n.wz-day-head{display:flex;align-items:baseline;column-gap:12px;margin:0 0 6px;}\n" +
  rule(".wz-day-h");

function day(label, n) {
  let chips = "";
  for (let i = 0; i < n; i++) chips += `<button class="chip">${String(8 + Math.floor(i / 3)).padStart(2, "0")}:${["00", "20", "40"][i % 3]}</button>`;
  return `<div class="wz-day"><div class="wz-day-head"><div class="wz-day-h">${label}</div></div><div class="wz-seg">${chips}</div></div>`;
}
const page = (rules) => `<!doctype html><html><head><style>
:root{--panel:#ffffff;--bg:#f5f5f2;--text:#1a1a1a;--fs-body:17px;--stznav-h:${NAV}px}
body{margin:0;background:var(--bg);font-family:sans-serif}
#stznav{position:sticky;top:0;z-index:20;height:${NAV}px;background:#0a6b3c}
.wz-card{background:var(--panel);border:1px solid #ddd;border-radius:14px;padding:16px 12px 18px;margin:300px 16px 900px}
.wz-seg{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px;margin-top:6px}
.chip{font-size:var(--fs-body);padding:13px 4px;border:1.5px solid #ccc;border-radius:11px;background:var(--bg)}
${rules}
</style></head><body><div id="stznav"></div><main><div class="sec"><div class="wz-card wz-card--slots"><div class="wz-slot-blocks">
<div class="wz-medico">${day("Mañana, miércoles 9", 16)}${day("Martes 15 de diciembre", 16)}</div>
</div></div></div></main></body></html>`;

let browser;
test.before(async () => { browser = await chromium.launch(); }, hookOptions());
test.after(async () => { await browser?.close(); });

for (const width of [390, 1280]) {
  test(`J6: scrolled into a day's hours, its date stays over them (${width}px)`, async () => {
    const p = await openPage(browser, { viewport: { width, height: 700 } });
    try {
      await p.setContent(page(RULES));
      const at = (i) => p.evaluate((k) => {
        const day = document.querySelectorAll(".wz-day")[k];
        const r = day.getBoundingClientRect();
        // scroll so the first two rows of this day's hours went under the header
        window.scrollTo(0, window.scrollY + r.top - 69 + 140);
        const h = day.querySelector(".wz-day-head").getBoundingClientRect();
        const hit = document.elementFromPoint(h.left + 4, h.top + h.height / 2);
        return { top: h.top, covered: !!hit && !!hit.closest(".wz-day-head"),
                 bg: getComputedStyle(day.querySelector(".wz-day-head")).backgroundColor };
      }, i);
      for (const i of [0, 1]) {
        const got = await at(i);
        assert.equal(Math.round(got.top), NAV, `day ${i + 1}: the heading sits under the header`);
        assert.ok(got.covered, `day ${i + 1}: the heading is on top of the hours under it`);
        assert.notEqual(got.bg, "rgba(0, 0, 0, 0)", "an opaque heading: hours never read through it");
      }
      // the second day's heading pushes the first one away: never two dates at once
      const first = await p.evaluate(() => document.querySelectorAll(".wz-day-head")[0].getBoundingClientRect().top);
      assert.ok(first < NAV, "the first day's heading left with its hours");
    } finally { await p.context().close(); }
  });
}

test("J6: at rest the hours stand where they always stood", async () => {
  const p = await openPage(browser, { viewport: { width: 390, height: 700 } });
  try {
    const geo = async (rules) => {
      await p.setContent(page(rules));
      // what the person sees: each date's text and each grid (the day's own box has no paint)
      return p.evaluate(() => [...document.querySelectorAll(".wz-day-h, .wz-seg, .chip")]
        .map((e) => Math.round(e.getBoundingClientRect().top * 10) / 10));
    };
    assert.deepEqual(await geo(RULES), await geo(BEFORE));
  } finally { await p.context().close(); }
});
