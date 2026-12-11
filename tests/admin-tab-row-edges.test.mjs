/* admin-tab-row-edges.test.mjs — a tab row wider than the screen (a doctor's
   card on a phone: five tabs, ~600px in 358) keeps one row and scrolls, but
   never shows a cut tab as if it were whole (ui-expert 2026-11-15,
   «Informaci»): the row snaps to whole tabs and the side that has more fades.
   The browser half (data-more set on a real 390 screen) is checked live.

   Run:  node --test tests/admin-tab-row-edges.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const SRC = readFileSync(new URL("../static/platform/admin-content.mjs", import.meta.url), "utf8");

test("the tab row snaps to whole tabs", () => {
  assert.match(SRC, /\.cnt-tabs\{[^}]*scroll-snap-type:x mandatory/);
  assert.match(SRC, /\.cnt-tab\{scroll-snap-align:start;/);
});

test("the side with more tabs fades out, on both sides and on each alone", () => {
  for (const sel of [/\.cnt-tabs\[data-more~=end\]\{[^}]*mask-image:linear-gradient\(to right/,
    /\.cnt-tabs\[data-more~=start\]\{[^}]*mask-image:linear-gradient\(to left/,
    /\.cnt-tabs\[data-more~=start\]\[data-more~=end\]\{[^}]*mask-image/]) assert.match(SRC, sel);
});

test("tabs that do not fit whole move into «Más», from the end, and the menu closes", () => {
  // ui-expert 2026-11-16: the fade alone still showed «Infor» on 390. Five tabs
  // need ~640px and one-word labels ~455px in 358, so the row keeps what fits.
  assert.match(SRC, /<details class="cnt-tabs-more" hidden><summary class="cnt-tab-more"><span class="cnt-tab-more-label">'\s*\+ esc\(T\("admin\.content\.catalog\.doctors\.tab_more", null, "Más"\)\)/);
  const fn = SRC.slice(SRC.indexOf("function wireTabEdges"), SRC.indexOf("function wireMedicoTabs"));
  assert.match(fn, /for \(var i = all\.length - 1; i >= 0 && overflows\(\); i--\) \{\s*menu\.insertBefore\(all\[i\], menu\.firstChild\);\s*label\(\);/);
  // The chosen tab inside the menu gives «Más» its (short) name.
  assert.match(fn, /moreLabel\.textContent = on \? \(short \? short\.textContent : \(on\.getAttribute\("aria-label"\) \|\| on\.textContent\)\) : moreText;/);
  // Moving the tabs never drops a keyboard user's focus, and a hidden «Más» is closed.
  assert.match(fn, /var focused = document\.activeElement;/);
  assert.match(fn, /focused\.focus\(\{ preventScroll: true \}\)/);
  assert.match(fn, /if \(more\.hidden\) more\.open = false;/);
  assert.doesNotMatch(fn, /row\.scrollLeft = 0/, "a refit never undoes the picked tab's scrollIntoView");
  // A phone row says one word for a long name; the menu and wide screens keep the name.
  assert.match(SRC, /tab\("agenda", T\("admin\.content\.catalog\.doctors\.tab_schedule", null, "Horarios de atención"\), T\("admin\.content\.catalog\.doctors\.tab_schedule_short", null, "Horarios"\)\)/);
  assert.match(SRC, /@media \(max-width:640px\)\{\.cnt-tabs>\.cnt-tab \.cnt-tab-full\{display:none;\}\.cnt-tabs>\.cnt-tab \.cnt-tab-short\{display:inline;\}\}/);
  assert.match(fn, /if \(!overflows\(\)\) row\.setAttribute\("data-fit", ""\);/);
  assert.match(fn, /requestAnimationFrame/, "a refit waits a frame: moving tabs resizes them");
  assert.match(fn, /more\.open = false/);
  // A row that fits no longer clips the menu; «Más» carries the underline of a tab inside it.
  assert.match(SRC, /\.cnt-tabs\[data-fit\]\{overflow:visible;\}/);
  assert.match(SRC, /\.cnt-tabs-more\[hidden\]\{display:none;\}/);
  assert.match(SRC, /\.cnt-tabs-more:has\(\.cnt-tab\.on\)>\.cnt-tab-more\{[^}]*border-bottom-color:var\(--accent\)/);
});

test("the doctor's card wires the edges and brings a chosen tab in whole", () => {
  assert.match(SRC, /if \(tabs\.length\) wireTabEdges\(tabs\[0\]\.parentNode\);/);
  assert.match(SRC, /tab\.scrollIntoView\(\{ block: "nearest", inline: "nearest" \}\)/);
  const fn = SRC.slice(SRC.indexOf("function wireTabEdges"), SRC.indexOf("function wireMedicoTabs"));
  assert.match(fn, /listen\(row, "scroll", update\)/);
  assert.match(fn, /ResizeObserver/);
  assert.match(fn, /ownRouteCleanup\(function \(\) \{ ro\.disconnect\(\); if \(frame\) cancelAnimationFrame\(frame\); \}\)/);
});
