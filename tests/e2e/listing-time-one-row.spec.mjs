// The time button and «Más horarios» share ONE row in every public list, at
// every width (the product owner, 2026-11-18: «no pongas los botones en 2
// renglones»; replaces 2026-11-16's wrap under pressure). The column takes the
// widest pair and the text columns wrap instead; nothing scrolls sideways.
// Checked on the server's markup with the listing module held, and again once
// the module has drawn its own table: both renderers must agree.
//
// And «Más horarios» opens the calendar first (2026-11-18): on a service that
// asks for a referral the grid of days and hours comes before «Subí tu orden»;
// the referral step appears only after a time is picked. The time button
// itself holds its time and goes straight to the referral.
import { test, expect, holdGate, note } from "./lib/fixtures.mjs";
import { resolveCatalogPath } from "./lib/listing-shift.mjs";

// All ten languages, through the real language cookie: each label on ONE line
// at 390 too (the product owner, 2026-11-18: all ten languages stay, the wrap
// gets fixed). «Más horarios» is short in every one of them
// (translate_locales.NOTES); Ukrainian «More time options» used to push the
// date inside the time button onto a second line.
const LANGS = ["es", "en", "pt", "fr", "it", "de", "ru", "uk", "ja", "zh"];
test.use({ appOptions: { dbName: "sana_turnos_test_e2e_listing_time_one_row", env: { LANGUAGES: LANGS.join(",") } } });

const MODULE = /\/static\/platform\/listing\.[a-f0-9]{8}\.mjs$/;
const WIDTHS = [1440, 1024, 768, 390, 320];
const PAGES = [
  { path: "/doctors" },
  { path: "/d/trauma-kine" },
  // The doctors list no longer links an area page (its specialty cell opens the service, 2026-11-24): named.
  { path: "/d/clinica" },
  { find: { from: "/centers", prefix: "/center/" } },
];

// Rows shaped like the live catalog's longest (names are FICTIONAL), each
// with a bookable time a few days out: «Sacar · lunes 23, 10:15».
function longRows() {
  const d = new Date(Date.now() + 5 * 864e5);
  const dia = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  const px = (hora) => ({ v: "", kind: "turno", dia, hora, sort: "0" + dia + hora });
  const row = (kind, i, extra) => ({
    href: `/${kind}/long-${i}`, turno_href: `/${kind}/long-${i}/book`,
    slot_href: `/${kind}/long-${i}/book?slot=${dia}T10:15`, info_href: `/${kind}/long-${i}/book?slots=1`,
    centro_href: "/center/long", orden: i % 2 === 0, proximo: px("10:15"), ...extra,
  });
  return {
    servicios: [
      row("service", 1, { nombre: "Ecografía obstétrica y ginecológica de alta resolución", centro: "Hospital Comunitario de Riverside, Anexo de Diagnóstico por Imágenes" }),
      row("service", 2, { nombre: "Electrocardiograma", centro: "CAPS Valeria del Mar Norte" }),
    ],
    medicos: [
      row("doctor", 1, { nombre: "María Florencia Etcheverry Larrañaga", avatar_ini: "M", avatar_c: 2,
        especialidad: "Medicina interna y terapéutica clínica del adulto mayor", centro: "Hospital Comunitario de Riverside, Anexo de Diagnóstico por Imágenes" }),
      row("doctor", 2, { nombre: "Juan Ignacio Quiroga", avatar_ini: "J", avatar_c: 4,
        especialidad: "Cardiología", centro: "CAPS Valeria del Mar Norte" }),
    ],
  };
}

// Every visible cell with both controls: are they on one line (vertical
// centers within 3px, boxes overlapping vertically), does each label keep to
// one line of its own, and does any listing box or the page scroll sideways.
function measure(page) {
  return page.evaluate(() => {
    // the label's own lines: its text boxes grouped by their top
    const lines = (el) => {
      const r = document.createRange();
      r.selectNodeContents(el);
      const tops = [...r.getClientRects()].filter((x) => x.width > 0).map((x) => x.top).sort((x, y) => x - y);
      return tops.reduce((n, t, i) => (i === 0 || t - tops[i - 1] > 4 ? n + 1 : n), 0);
    };
    const vw = document.documentElement.clientWidth;
    const out = { cells: 0, wrapped: [], scroll: [], broken: [], page: document.documentElement.scrollWidth - vw };
    for (const cell of document.querySelectorAll(".lst-timecell")) {
      const more = cell.querySelector(".lst-more");
      if (!more || !cell.offsetParent) continue;
      const a = cell.firstElementChild.getBoundingClientRect();
      const b = more.getBoundingClientRect();
      out.cells += 1;
      for (const el of [cell.firstElementChild, more]) {
        if (lines(el) > 1) out.broken.push(`«${el.innerText.trim().replace(/\s+/g, " ")}» on ${lines(el)} lines`);
      }
      // a cell measured without the listing's sheet proves nothing
      if (!getComputedStyle(cell).display.includes("flex")) out.unstyled = (out.unstyled || 0) + 1;
      const centers = Math.abs((a.top + a.bottom) / 2 - (b.top + b.bottom) / 2);
      if (centers > 3 || b.top >= a.bottom || a.top >= b.bottom) {
        const where = cell.closest("[data-listado]");
        out.wrapped.push(`«${cell.firstElementChild.textContent.trim()}» +${Math.round(b.top - a.top)}px` +
          ` in ${where?.id || "a list"} (cell ${Math.round(cell.getBoundingClientRect().width)}px,` +
          ` td ${Math.round(cell.closest("td")?.getBoundingClientRect().width || 0)}px)`);
      }
      // a row clips what spills out of it (overflow-x:clip): no scroll to
      // see, the link is just cut, so «Más horarios» must end inside its row
      const row = cell.closest("tr")?.getBoundingClientRect();
      if (row && b.right > row.right + 1) {
        out.clipped = out.clipped || [];
        out.clipped.push(`«${more.textContent.trim()}» ${Math.round(b.right - row.right)}px past its row`);
      }
    }
    for (const sc of document.querySelectorAll(".lst-scroll")) {
      if (sc.offsetParent && sc.scrollWidth > sc.clientWidth + 1) out.scroll.push(sc.scrollWidth - sc.clientWidth);
    }
    // Where each row is a grid of its own (the doctor table at 901–1120), a
    // wider pair must widen the column of the whole table, not of its row:
    // the time cells, and the header's, start on one vertical.
    out.columns = [];
    for (const table of document.querySelectorAll(".lst-table")) {
      const cells = [...table.querySelectorAll("tr > .lst-col-proximo")]
        .filter((c) => c.offsetParent && getComputedStyle(c.parentElement).display === "grid");
      const lefts = [...new Set(cells.map((c) => Math.round(c.getBoundingClientRect().left)))];
      if (lefts.length > 1) out.columns.push(`${cells.length} cells start at ${lefts.join("/")}px`);
    }
    return out;
  });
}

const sheetsLoaded = (page) => page.waitForFunction(() =>
  [...document.querySelectorAll('link[rel="stylesheet"]')].every((l) => l.sheet), null, { timeout: 15_000 });

// Spanish, the installation's language, down to a 320px phone; every other
// language at the phone width, and the longest one at the tablet's too.
const CASES = [...WIDTHS.map((width) => ["es", width]), ...LANGS.filter((l) => l !== "es").map((l) => [l, 390]), ["uk", 1024]];

for (const [lang, width] of CASES) {
  test(`time and «Más horarios» stay on one row at ${width}px (${lang}), server markup and module`, async ({ page, request, baseURL, cleanup }, testInfo) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    if (lang !== "es") await page.context().addCookies([{ name: "lang", value: lang, url: baseURL }]);
    let total = 0;
    const failures = [];
    for (const target of PAGES) {
      const url = await resolveCatalogPath(request, baseURL, target);
      const module = holdGate(cleanup);
      await page.unrouteAll({ behavior: "ignoreErrors" });
      await page.route(MODULE, async (route) => { await module.held; await route.continue(); });
      // A module script holds DOMContentLoaded, so the navigation waits only for the response.
      await page.goto(url, { waitUntil: "commit", timeout: 30_000 });
      await expect(page.locator("footer.site")).toBeAttached({ timeout: 10_000 });
      await sheetsLoaded(page);
      await page.evaluate(() => document.fonts.ready);
      const server = await measure(page);
      module.release();
      await page.waitForLoadState("load");
      await expect(page.locator('[data-listado] .lst-slot:not([data-ssr-match="1"])')).toHaveCount(0);
      await sheetsLoaded(page);
      const drawn = await measure(page);
      for (const [phase, m] of [["server", server], ["module", drawn]]) {
        if (m.wrapped.length) failures.push(`${url} ${phase}: ${m.wrapped.length}/${m.cells} wrapped: ${m.wrapped.slice(0, 3).join(", ")}`);
        if (m.clipped) failures.push(`${url} ${phase}: clipped: ${m.clipped.slice(0, 3).join(", ")}`);
        if (m.broken.length) failures.push(`${url} ${phase}: ${m.broken.length} labels wrap: ${m.broken.slice(0, 3).join(", ")}`);
        if (m.scroll.length) failures.push(`${url} ${phase}: a listing scrolls sideways by ${m.scroll.join(", ")}px`);
        if (m.page > 1) failures.push(`${url} ${phase}: the page scrolls sideways by ${m.page}px`);
        if (m.unstyled) failures.push(`${url} ${phase}: ${m.unstyled}/${m.cells} cells measured without the listing sheet`);
        if (m.columns.length) failures.push(`${url} ${phase}: the time column zig-zags: ${m.columns.join("; ")}`);
      }
      if (server.cells !== drawn.cells) failures.push(`${url}: ${server.cells} pairs in the server markup, ${drawn.cells} after the module`);
      note(testInfo, `${width}px ${url}: ${drawn.cells} pairs`);
      total += drawn.cells;
    }
    // The example pack's names are short; the live ones are not, and that is
    // where the pair used to wrap (8 of 13 rows of /d/diagnostico at 1440).
    // Long FICTIONAL rows through the module the page ships, as direct
    // children of .wrap where the server puts its own listings; on the home
    // page, which has no listing of its own, the module links the sheet
    // itself (listing-long-name-fit does the same).
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.goto("/", { waitUntil: "load" });
    await page.evaluate(async (rows) => {
      const mod = await import(window.SANA_STATIC["platform/listing.mjs"]);
      const wrap = document.querySelector(".wrap");
      const mount = (id, spec) => {
        const el = document.createElement("div");
        el.className = "sec";
        el.id = id;
        wrap.appendChild(el);
        mod.render(el, spec);
      };
      mount("long-servicios", { cols: ["servicio", "centro", "proximo", "orden"], rows: rows.servicios, options: { rowHref: "href" } });
      mount("long-medicos", { cols: ["medico", "especialidad", "centro", "orden", "proximo"], rows: rows.medicos, options: { rowHref: "href" } });
    }, longRows());
    await expect(page.locator("#long-medicos .lst-timecell .lst-more").first()).toBeVisible();
    await expect(page.locator("html")).toHaveAttribute("lang", lang);
    // the catalog's own label, not the Spanish fallback
    if (lang !== "es") await expect(page.locator("#long-medicos .lst-more").first()).not.toHaveText("M\u00e1s horarios");
    await page.waitForFunction(() => {
      const links = [...document.querySelectorAll("link[data-lst-css]")];
      return links.length > 0 && links.every((l) => l.sheet);
    }, null, { timeout: 15_000 });
    await sheetsLoaded(page);
    const long = await measure(page);
    if (long.wrapped.length) failures.push(`long names: ${long.wrapped.length}/${long.cells} wrapped: ${long.wrapped.slice(0, 3).join(", ")}`);
    if (long.clipped) failures.push(`long names: clipped: ${long.clipped.slice(0, 3).join(", ")}`);
    if (long.broken.length) failures.push(`long names: ${long.broken.length} labels wrap: ${long.broken.slice(0, 3).join(", ")}`);
    if (long.scroll.length || long.page > 1) failures.push(`long names scroll sideways (${long.scroll.join(", ")} / page ${long.page}px)`);
    if (long.unstyled) failures.push(`long names: ${long.unstyled}/${long.cells} cells measured without the listing sheet`);
    if (long.columns.length) failures.push(`long names: the time column zig-zags: ${long.columns.join("; ")}`);

    // The home page's search draws the same rows through search.mjs.
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.goto("/", { waitUntil: "load" });
    await page.fill("#q", "Hospital");
    await expect(page.locator("#resultados .lst-timecell .lst-more").first()).toBeVisible({ timeout: 15_000 });
    await sheetsLoaded(page);
    const search = await measure(page);
    if (search.wrapped.length) failures.push(`home search: ${search.wrapped.length}/${search.cells} wrapped: ${search.wrapped.slice(0, 3).join(", ")}`);
    if (search.clipped) failures.push(`home search: clipped: ${search.clipped.slice(0, 3).join(", ")}`);
    if (search.broken.length) failures.push(`home search: ${search.broken.length} labels wrap: ${search.broken.slice(0, 3).join(", ")}`);
    if (search.scroll.length || search.page > 1) failures.push(`home search scrolls sideways (${search.scroll.join(", ")} / page ${search.page}px)`);
    if (search.unstyled) failures.push(`home search: ${search.unstyled}/${search.cells} cells measured without the listing sheet`);
    if (search.columns.length) failures.push(`home search: the time column zig-zags: ${search.columns.join("; ")}`);
    total += search.cells;

    // A doctor's and a service's own page: the band's time button and «Más horarios».
    for (const url of await bandPages(request, baseURL)) {
      await page.goto(url, { waitUntil: "load" });
      await page.evaluate(() => document.fonts.ready);
      const band = await measureBand(page);
      if (band.centers > 3) failures.push(`${url} band: «Más horarios» ${Math.round(band.centers)}px off the button's line`);
      if (band.right > 0 || band.page > 1) failures.push(`${url} band runs past the screen (${JSON.stringify(band)})`);
      // each label on one line in every language and at every width (the
      // product owner, 2026-11-18): no exemption for a long language any more
      if (band.lines > 1 || band.overflow > 1) failures.push(`${url} band: «${band.label}» does not fit its button (${band.lines} lines, ${band.overflow}px over)`);
      // the band measures the catalog's own label, not the Spanish fallback
      if (lang !== "es" && band.more === "Más horarios") failures.push(`${url} band: «Más horarios» is the Spanish fallback in ${lang}`);
      if (band.moreLines > 1 || band.moreOverflow > 1) failures.push(`${url} band: «${band.more}» does not fit its button (${band.moreLines} lines, ${band.moreOverflow}px over)`);
    }

    expect(total, "the example pack has time + «Más horarios» pairs to measure").toBeGreaterThan(0);
    expect(failures).toEqual([]);
  });
}

// The band's label follows the hour of the run: «Hoy, …» by day, the longer
// «Mañana, 07:00» in the evening; a first time later in the week takes the
// week form. Each at a 320px phone, at any hour: write what the server renders
// then into every form of the label, change the card's width so the band fit
// measures again (it follows the card through a ResizeObserver and fits in the
// next frame, not on the window's resize), and wait for both labels on one
// line, side by side.
const EVENING = [
  { full: "Sacar mañana, 07:00", bare: "Mañana, 07:00" },
  { full: "Sacar el mié 25, 08:00", bare: "Mié 25, 08:00" },
];
const frame = (page) => page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));

test("the evening's «Mañana, 07:00» and a week date keep to one line beside «Más horarios» at 320px", async ({ page, request, baseURL }) => {
  test.setTimeout(90_000);
  await page.setViewportSize({ width: 320, height: 800 });
  for (const url of await bandPages(request, baseURL)) {
    await page.goto(url, { waitUntil: "load" });
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(".mp-band-actions .mp-cta .mp-when-b"), `${url}: a bare date in the band`).toHaveCount(1);
    for (const label of EVENING) {
      await page.evaluate(({ full, bare }) => {
        const cta = document.querySelector(".mp-band-actions .mp-cta");
        for (const el of cta.querySelectorAll(".mp-when-f, .mp-when-l, .mp-when-s")) el.textContent = full;
        cta.querySelector(".mp-when-b").textContent = bare;
      }, label);
      await page.setViewportSize({ width: 330, height: 800 });
      await frame(page);
      await page.setViewportSize({ width: 320, height: 800 });
      await frame(page);
      await expect.poll(async () => {
        const b = await measureBand(page);
        return {
          label: b.label,
          fits: b.lines === 1 && b.overflow <= 1,
          moreFits: b.moreLines === 1 && b.moreOverflow <= 1,
          row: b.centers <= 3,
          onScreen: b.right <= 0 && b.page <= 1,
        };
      }, { message: `${url}: «${label.bare}» on one line beside «Más horarios»` })
        .toEqual({ label: label.bare, fits: true, moreFits: true, row: true, onScreen: true });
    }
  }
});

// The band's time button and «Más horarios», measured once for both tests.
function measureBand(page) {
  return page.evaluate(() => {
    const cta = document.querySelector(".mp-band-actions .mp-cta");
    const more = document.querySelector(".mp-band-actions .mp-more");
    const a = cta.getBoundingClientRect();
    const b = more.getBoundingClientRect();
    // the label's own lines: the height of its text over one line's height
    const lines = (el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const cs = getComputedStyle(el);
      const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.25;
      return Math.round(range.getBoundingClientRect().height / lh);
    };
    return {
      label: cta.innerText.trim(),
      more: more.innerText.trim(),
      lines: lines(cta),
      moreLines: lines(more),
      overflow: cta.scrollWidth - cta.clientWidth,
      moreOverflow: more.scrollWidth - more.clientWidth,
      centers: Math.abs((a.top + a.bottom) / 2 - (b.top + b.bottom) / 2),
      right: Math.max(a.right, b.right) - document.documentElement.clientWidth,
      page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    };
  });
}

// The first doctor page and the first service page (linked from an area page)
// whose band offers a time and «Más horarios»; found once per server.
const bandPagesOf = new Map();
function bandPages(request, baseURL) {
  if (!bandPagesOf.has(baseURL)) bandPagesOf.set(baseURL, findBandPages(request, baseURL));
  return bandPagesOf.get(baseURL);
}
async function findBandPages(request, baseURL) {
  const pages = [];
  for (const [from, prefix] of [["/doctors", "/doctor/"], ["/d/trauma-kine", "/service/"]]) {
    const html = await (await request.get(baseURL + from)).text();
    const hrefs = [...new Set(Array.from(html.matchAll(/href="([^"?#]+)"/g), (m) => m[1]))]
      .filter((href) => href.startsWith(prefix) && !href.endsWith("/book"));
    for (const href of hrefs) {
      const body = await (await request.get(baseURL + href)).text();
      if (body.includes("mp-band-actions") && body.includes("mp-more")) { pages.push(href); break; }
    }
  }
  expect(pages, "a doctor page and a service page with a time band").toHaveLength(2);
  return pages;
}

// The first row of a service that asks for a referral and has a time, on an
// area or center page: its «Más horarios» and its time button.
async function referralRow(page, request, baseURL) {
  const html = await (await request.get(baseURL + "/doctors")).text();
  const areas = [...new Set(Array.from(html.matchAll(/href="(\/d\/[^"?#]+)"/g), (m) => m[1]))];
  for (const url of ["/d/trauma-kine", "/d/diagnostico", ...areas]) {
    await page.goto(url, { waitUntil: "load" });
    const found = await page.evaluate(() => {
      // The referral is said once, by the group header above its rows
      // («Con orden», .lst-grp-l), or by the row's own .lst-orden when the
      // group is mixed: there is no referral button in a card any more.
      let group = "";
      for (const tr of document.querySelectorAll("tr")) {
        if (tr.classList.contains("lst-grp")) group = tr.querySelector(".lst-grp-l")?.textContent || "";
        // a service row of its own, not a doctor's inside it (that one always
        // carried ?slots=1&medico=)
        const more = tr.querySelector('a.lst-more[href^="/service/"]:not([href*="medico="])');
        const time = tr.querySelector('.lst-timecell a.lst-time[href*="slot="]');
        if ((tr.querySelector(".lst-orden") || /orden/i.test(group)) && more && time) {
          return { more: more.getAttribute("href"), time: time.getAttribute("href") };
        }
      }
      return null;
    });
    if (found) return { url, ...found };
  }
  throw new Error("no service row with a referral and a time on any area page");
}

for (const width of [1440, 390]) {
  test(`«Más horarios» on a referral service shows the calendar before the referral at ${width}px`, async ({ page, request, baseURL }) => {
    test.setTimeout(90_000);
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    const row = await referralRow(page, request, baseURL);
    expect(row.more, "«Más horarios» asks for the grid").toMatch(/[?&]slots=1(&|$)/);

    await page.locator(`a.lst-more[href="${row.more}"]`).first().click();
    await expect(page).toHaveURL(/[?&]slots=1(&|$)/);
    const hour = page.locator("[data-hora]").first();
    await expect(hour).toBeVisible({ timeout: 15_000 });
    await expect(page.locator("#wz-noorden"), "no referral step before a time is picked").toHaveCount(0);

    await hour.click();
    await expect(page.locator("#wz-noorden"), "the referral comes after the time").toBeVisible({ timeout: 15_000 });
  });

  test(`the time button on a referral service holds its time and asks for the referral at ${width}px`, async ({ page, request, baseURL }) => {
    test.setTimeout(90_000);
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    const row = await referralRow(page, request, baseURL);
    await page.locator(`a.lst-time[href="${row.time}"]`).first().click();
    await expect(page).toHaveURL(/[?&]slot=\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/);
    await expect(page.locator("#wz-noorden")).toBeVisible({ timeout: 15_000 });
    await expect(page.locator("[data-hora]:visible")).toHaveCount(0);
  });
}
