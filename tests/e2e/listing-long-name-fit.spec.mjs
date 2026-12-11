// Browser regression for the listing engine's internal horizontal overflow
// with long names (objective astra-listing-long-name-fit, 2026-09-05).
//
// The defect: at desktop widths a long center/service name (nowrap cell)
// pushes the table's min-content width past .lst-scroll, so the appointment
// pill and its "More times" link land OUTSIDE the visible listing box — while
// document.scrollWidth still equals the viewport, because .lst-scroll
// (overflow-x:auto) absorbs the overflow internally. A page-only overflow
// probe passes; the bug is invisible to it. That is why this test measures
// every cell's bounding box against the .lst-scroll CLIENT box, not against
// the document.
//
// Reproduction is the real engine on a real served page: the harness boots
// the app against the synthetic example-town pack, we open the home page and
// render TWO extra mounts through the REAL module URL from
// window.SANA_STATIC (the same fingerprinted listing.<hash>.mjs every page
// loads) — a services table (servicio · centro · orden · próximo, the
// cluster/search consumer) and a doctors table (medico · especialidad ·
// centro · orden · próximo with avatar, the /doctors consumer). Rows carry
// FICTIONAL long Spanish and English names; no pack or catalog data is
// touched. Both pages' languages are exercised (es default, en through the
// real persisted language cookie on a LANGUAGES=es,en server).
//
// Acceptance (per width 360/390/768/1024/1280/1440, per language, per consumer):
// no page-level horizontal overflow, no internal .lst-scroll overflow, and
// every cell / appointment text / action link fully inside both the listing
// box and the viewport. Nothing hidden, clipped or truncated to get there.
//
// Port of tests/e2e/listing-long-name-fit.e2e.mjs (2 tests, same titles, same order).
//
// Differences from the node:test original:
// - The app is the worker-scoped `app` fixture (same dbName, `LANGUAGES=es,en`); the page is
//   the runner's `page` (default 1280x720, resized per width exactly as before).
// - Evidence screenshots (full page per width, plus the two mounts at 390 and 1280) go through
//   `saveShot` into the same directory (`LISTING_FIT_QA_DIR`, else the artifacts tree via
//   `artifactPath`, which honours TURNOS_E2E_ARTIFACTS_DIR) and are attached to the report.
//   The original hard-coded `~/.claude/artifacts`, the same default.
// - Waits are web-first where the original called `waitForSelector`/`count()` and compared
//   (`toBeVisible`, `toBeAttached`, `toHaveText` with `useInnerText`); the readiness waits
//   on the native module URL, the chat-open class and the «no CSS transition running»
//   settle stay `waitForFunction`/`evaluate`: they wait for a state, they are not sleeps.
//   The fit probes themselves are unchanged point-in-time `page.evaluate` snapshots.
// - Locators: ids/classes stay CSS (#fit-*, .lst-*, #stz-chat-*): the geometry of exactly
//   those nodes is the claim.
import path from "node:path";
import { test, expect, saveShot, artifactPath } from "./lib/fixtures.mjs";

test.use({
  appOptions: {
    dbName: "sana_turnos_test_e2e_listing_fit",
    // LANGUAGES=es,en: the real ?lang= switch must be enabled for the English
    // leg — the listing's own labels and the date phrases come from the real
    // request-scoped catalog pipeline, not from a fixture dictionary.
    env: { LANGUAGES: "es,en" },
  },
});

const QA_DIR = process.env.LISTING_FIT_QA_DIR ||
  artifactPath("human-rounds", "listing-fit", `${Date.now()}-${process.pid}`);

// 1440: beside the open chat the page rests at 1000px, inside the 901–1120
// container band (TASK-28) — 1280 only passes through it while animating.
const WIDTHS = [360, 390, 768, 1024, 1280, 1440];

const tomorrow = (() => {
  const d = new Date(Date.now() + 864e5);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") +
    "-" + String(d.getDate()).padStart(2, "0");
})();
const nextWeek = (() => {
  const d = new Date(Date.now() + 12 * 864e5);
  return d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") +
    "-" + String(d.getDate()).padStart(2, "0");
})();

// FICTIONAL catalog rows (never real people or services): long names chosen
// to exceed any column at the widths under test, in both site languages.
const ROWS_ES = {
  servicios: [
    {
      nombre: "Programa de Detección Temprana y Seguimiento de Enfermedades Crónicas No Transmisibles del Partido",
      centro: "Hospital Interzonal de Agudos y Centro de Especialidades Médicas Ambulatorias del Norte",
      proximo: { v: "Mañana, 09:30", kind: "turno", dia: tomorrow, hora: "09:30", sort: "0" + tomorrow + "09:30" },
      href: "/service/fit-1", turno_href: "/service/fit-1/book",
      slot_href: "/service/fit-1/book?slot=" + tomorrow + "T09:30",
      info_href: "/service/fit-1/book?slots=1",
      centro_href: "/center/fit-norte", orden: false,
    },
    {
      nombre: "Clínica médica",
      centro: "Centro de Atención Primaria y Especialidades Médicas Ambulatorias Riverside de las Sierras Grandes",
      proximo: { v: "", kind: "turno", dia: nextWeek, hora: "15:00", sort: "0" + nextWeek + "15:00" },
      href: "/service/fit-2", turno_href: "/service/fit-2/book",
      slot_href: "/service/fit-2/book?slot=" + nextWeek + "T15:00",
      info_href: "/service/fit-2/book?slots=1",
      centro_href: "/center/fit-rincon", orden: true,
    },
    {
      nombre: "Extracciones de laboratorio",
      centro: "Anexo del Hospital Escuela Regional de Alta Complejidad y Centro de Diagnóstico Avanzado del Sur",
      proximo: { v: "Por orden de llegada", kind: "walkin", sort: "1b" },
      href: "/service/fit-3", turno_href: "/service/fit-3",
      info_href: "/service/fit-3", centro_href: "/center/fit-sur",
    },
    {
      nombre: "Consulta de medicina del deportista y evaluación funcional del aparato locomotor",
      centro: "CAPS",
      proximo: { v: "Te confirma el centro", kind: "solicitud", sort: "2" },
      href: "/service/fit-4", turno_href: "/service/fit-4/book",
      centro_href: "/center/fit-caps", orden: true,
    },
    {
      // «Sin turnos» + the one dotted link «Cuándo hay» (2026-12-01; the
      // date sentence held on one line took the whole spare width, 2026-11-13).
      nombre: "Control de salud integral",
      centro: "CAPS",
      proximo: { v: "", kind: "solicitud", habilita: { estado: "fecha", dia: nextWeek, hora: "08:00" }, sort: "2" },
      href: "/service/fit-5", turno_href: "/service/fit-5/book",
      centro_href: "/center/fit-caps", orden: false,
    },
    {
      // A center's name is one unit on a phone: «CAPS Valeria del Mar» moves
      // to the next line whole, never «CAPS / Valeria del Mar» (2026-11-16).
      nombre: "Consultorio de psicopedagogía infantil",
      centro: "CAPS Valeria del Mar Norte",
      proximo: { v: "", kind: "solicitud", sort: "2" },
      href: "/service/fit-6", turno_href: "/service/fit-6/book",
      centro_href: "/center/fit-valeria", orden: true,
    },
  ],
  medicos: [
    {
      nombre: "Alejo Varela Noguera y de la Fuente",
      avatar_ini: "A", avatar_c: 2,
      especialidad: "Medicina interna y terapéutica clínica del adulto mayor",
      centro: "Hospital Interzonal de Agudos y Centro de Especialidades Médicas Ambulatorias del Norte",
      proximo: { v: "Mañana, 10:15", kind: "turno", dia: tomorrow, hora: "10:15", sort: "0" + tomorrow + "10:15" },
      href: "/doctor/fit-1", turno_href: "/doctor/fit-1/book",
      slot_href: "/doctor/fit-1/book?slot=" + tomorrow + "T10:15",
      info_href: "/doctor/fit-1/book?slots=1",
      centro_href: "/center/fit-norte", orden: true,
    },
    {
      nombre: "Rosa Rivero Cárdenas de Abbatiello",
      avatar_ini: "R", avatar_c: 4,
      especialidad: "Cardiología clínica y ecocardiografía de estrés",
      centro: "Centro de Atención Primaria y Especialidades Médicas Ambulatorias Riverside de las Sierras Grandes",
      // The longest walk-in label: the desk that gives the appointment, named
      // (2026-11-16). Beside the avatar on a phone it has to wrap, not run
      // past the row.
      proximo: { v: "Pedí el turno en persona en CAPS Valeria del Mar", kind: "walkin", sort: "1c", admision: true,
                 admision_centro: "CAPS Valeria del Mar", admision_href: "/center/fit-valeria" },
      href: "/doctor/fit-2", turno_href: "/doctor/fit-2",
      info_href: "/doctor/fit-2", centro_href: "/center/fit-rincon", orden: false,
    },
    {
      nombre: "Marta Quiroga",
      avatar_ini: "M", avatar_c: 1,
      especialidad: "Dermatología",
      centro: "CAPS",
      proximo: { v: "", kind: "solicitud", habilita: { estado: "fecha", dia: nextWeek, hora: "08:00" }, sort: "2" },
      href: "/doctor/fit-3", turno_href: "/doctor/fit-3/book",
      centro_href: "/center/fit-caps", orden: true,
    },
  ],
};

const ROWS_EN = {
  servicios: [
    {
      nombre: "Comprehensive Community Health Screening and Chronic Disease Follow-Up Program",
      centro: "Northside Community Specialty Clinic and Ambulatory Diagnostic Center of the Northern Metropolitan Region",
      proximo: { v: "", kind: "turno", dia: tomorrow, hora: "09:30", sort: "0" + tomorrow + "09:30" },
      href: "/service/fit-1", turno_href: "/service/fit-1/book",
      slot_href: "/service/fit-1/book?slot=" + tomorrow + "T09:30",
      info_href: "/service/fit-1/book?slots=1",
      centro_href: "/center/fit-north", orden: false,
    },
    {
      nombre: "Pediatric Developmental Assessment and Early Intervention Referral Clinic",
      centro: "Eastside Teaching Hospital Annex and Regional Outpatient Specialty Wing",
      proximo: { v: "", kind: "turno", dia: nextWeek, hora: "15:00", sort: "0" + nextWeek + "15:00" },
      href: "/service/fit-2", turno_href: "/service/fit-2/book",
      slot_href: "/service/fit-2/book?slot=" + nextWeek + "T15:00",
      info_href: "/service/fit-2/book?slots=1",
      centro_href: "/center/fit-east", orden: true,
    },
    {
      nombre: "Walk-in blood draw",
      centro: "Southside Neighborhood Health Center and Community Care Annex",
      proximo: { v: "In order of arrival", kind: "walkin", sort: "1b" },
      href: "/service/fit-3", turno_href: "/service/fit-3",
      info_href: "/service/fit-3", centro_href: "/center/fit-south",
    },
    {
      nombre: "Comprehensive health check-up",
      centro: "CAPS",
      proximo: { v: "", kind: "solicitud", habilita: { estado: "fecha", dia: nextWeek, hora: "08:00" }, sort: "2" },
      href: "/service/fit-5", turno_href: "/service/fit-5/book",
      centro_href: "/center/fit-caps", orden: false,
    },
  ],
  medicos: [
    {
      nombre: "Magdalena Teresa Fitzwilliam-Ordóñez y Bermejillo",
      avatar_ini: "M", avatar_c: 1,
      especialidad: "Internal medicine and adult primary care",
      centro: "Northside Community Specialty Clinic and Ambulatory Diagnostic Center of the Northern Metropolitan Region",
      proximo: { v: "", kind: "turno", dia: tomorrow, hora: "10:15", sort: "0" + tomorrow + "10:15" },
      href: "/doctor/fit-1", turno_href: "/doctor/fit-1/book",
      slot_href: "/doctor/fit-1/book?slot=" + tomorrow + "T10:15",
      info_href: "/doctor/fit-1/book?slots=1",
      centro_href: "/center/fit-north", orden: true,
    },
    {
      nombre: "Martha Quiroga",
      avatar_ini: "M", avatar_c: 3,
      especialidad: "Dermatology",
      centro: "CAPS",
      proximo: { v: "", kind: "solicitud", habilita: { estado: "fecha", dia: nextWeek, hora: "08:00" }, sort: "2" },
      href: "/doctor/fit-3", turno_href: "/doctor/fit-3/book",
      centro_href: "/center/fit-caps", orden: false,
    },
  ],
};

// Renders both mounts through the REAL module the page itself ships, as
// direct children of .wrap — the ≥1121px breakout (.wrap>[data-listado]) is
// part of the bug's conditions, so the mounts must sit exactly where the
// server puts its own listings.
async function injectFitMounts(page, lang) {
  await page.evaluate(async ({ lang }) => {
    const rows = lang === "en" ? window.__FIT_ROWS_EN : window.__FIT_ROWS_ES;
    const mod = await import(window.SANA_STATIC["platform/listing.mjs"]);
    const wrap = document.querySelector(".wrap");
    // The doctors' table three ways: the search page (every column), a
    // center's page (no Centro) and a study's «Quién atiende» (no Centro, no
    // Orden) — the 901–1120 grid must have one track per shown column.
    const DOCTOR_COLS = {
      // /doctors keeps Centro on a phone too (review 2026-11-15, P6/D17)
      "fit-medicos": ["medico", "especialidad", "centro", "orden", "proximo"],
      "fit-medicos-centro": ["medico", "especialidad", "orden", "proximo"],
      "fit-medicos-estudio": ["medico", "especialidad", "proximo"],
    };
    for (const id of ["fit-servicios", ...Object.keys(DOCTOR_COLS)]) {
      document.getElementById(id)?.remove();
      const el = document.createElement("div");
      el.className = "sec";
      el.id = id;
      wrap.appendChild(el);
      mod.render(el, id === "fit-servicios"
        ? { cols: ["servicio", "centro", "proximo", "orden"], rows: rows.servicios,
            options: { rowHref: "href", search: true, searchGroup: "fit-cluster",
                       searchPlaceholder: "Servicio, centro o localidad",
                       searchLabel: "Buscar servicio, centro o localidad" } }
        : { cols: DOCTOR_COLS[id],
            rows: rows.medicos,
            options: { title: "Médicos y profesionales", rowHref: "href", searchGroup: "fit-cluster" } });
    }
  }, { lang });
  await listingCssReady(page);
}

// The module appends `<link data-lst-css>` when the page has none (the home page
// has none); the sheet arrives after the table is drawn, and a width, a gutter or a
// focus ring measured before it is the browser's default, not the listing's.
async function listingCssReady(page) {
  await page.waitForFunction(() => {
    const links = [...document.querySelectorAll("link[data-lst-css]")];
    return links.length > 0 && links.every((l) => l.sheet);
  }, null, { timeout: 15000 });
}

// The probe the page-only assertion cannot replace: every visible datum of
// the mounts must fit inside BOTH its .lst-scroll's client box and the
// viewport. Returns the offenders (empty = pass) plus both overflow metrics.
async function probeFit(page, lang) {
  return page.evaluate(({ lang }) => {
    const vw = document.documentElement.clientWidth;
    const pageHOverflow = document.documentElement.scrollWidth - vw;
    const bad = [];
    const internal = [];
    const mounts = ["fit-servicios", "fit-medicos", "fit-medicos-centro", "fit-medicos-estudio"]
      .map((id) => document.getElementById(id));
    for (const mount of mounts) {
      if (!mount) { bad.push({ lang, mount: "missing", cls: "", what: "mount not rendered" }); continue; }
      mount.querySelectorAll(".lst-scroll").forEach((sc) => {
        if (sc.scrollWidth > sc.clientWidth + 1) {
          internal.push({ mount: mount.id, over: sc.scrollWidth - sc.clientWidth });
        }
      });
      const cells = mount.querySelectorAll(
        ".lst-table th, .lst-table td, .lst-time, .lst-more, .lst-timecell, .lst-time-note, " +
        ".lst-name, .lst-txt, .lst-open, .lst-open-note, .lst-when, .lst-orden, " +
        ".lst-person-specialty, .lst-action, .lst-closed, .lst-closed-head, .lst-closed-next");
      // A cell whose content is taller than the cell paints over the next
      // row (the doctor grid's fixed 56px cell under «Más horarios», 2026-11-13).
      mount.querySelectorAll(".lst-table tbody td").forEach((td) => {
        if (td.offsetParent && td.scrollHeight > td.clientHeight + 1) {
          bad.push({ lang, mount: mount.id, cls: String(td.className).slice(0, 50),
                     what: `spills: content ${td.scrollHeight}px tall in a ${td.clientHeight}px cell` });
        }
      });
      // A grid row with more tracks than shown cells leaves an empty track
      // mid-row (a center's page in the 901–1120 band, 2026-11-13).
      mount.querySelectorAll(".lst-table tbody tr").forEach((tr) => {
        const cs = getComputedStyle(tr);
        if (cs.display !== "grid") return;
        // a row on subgrid reads «subgrid [] [] …» (its lines, not tracks):
        // its tracks are the table's (2026-11-18)
        const tpl = cs.gridTemplateColumns.trim().startsWith("subgrid")
          ? getComputedStyle(tr.closest(".lst-table")).gridTemplateColumns
          : cs.gridTemplateColumns;
        const tracks = tpl.trim().split(/\s+/).length;
        const shown = [...tr.children].filter((td) => getComputedStyle(td).display !== "none").length;
        if (tracks !== shown) {
          bad.push({ lang, mount: mount.id, cls: "lst-table tr",
                     what: `${tracks} grid tracks for ${shown} shown cells` });
        }
      });
      cells.forEach((el) => {
        const r = el.getBoundingClientRect();
        if (r.width === 0 && r.height === 0) return;
        const sc = el.closest(".lst-scroll");
        const limit = sc ? sc.getBoundingClientRect().left + sc.clientWidth : vw;
        const cap = Math.min(limit, vw);
        if (r.right > cap + 1 || r.left < -1) {
          bad.push({ lang, mount: mount.id, cls: String(el.className).slice(0, 60),
                     what: `ends at ${Math.round(r.right)}px, limit ${Math.round(cap)}px` });
        }
      });
    }
    const avatars = [...document.querySelectorAll('[id^="fit-medicos"] .lst-linkcell--av')].map((link) => {
      const avatar = link.querySelector(".lst-av")?.getBoundingClientRect();
      const name = link.querySelector(".lst-name")?.getBoundingClientRect();
      const copy = link.querySelector(".lst-person-copy")?.getBoundingClientRect();
      const action = link.closest("tr")?.querySelector(".lst-td-proximo")?.getBoundingClientRect();
      return {
        display: getComputedStyle(link).display,
        avatarRight: Math.round(avatar?.right || 0),
        nameLeft: Math.round(name?.left || 0),
        copyBottom: copy?.bottom || 0,
        actionTop: action?.top || 0,
        stacked: getComputedStyle(link.closest("tr")).display === "block",
      };
    });
    return { vw, pageHOverflow, internal, bad: bad.slice(0, 12), avatars };
  }, { lang });
}

for (const lang of ["es", "en"]) {
  test(`listing keeps long ${lang.toUpperCase()} names inside the listing and the viewport at every width`, async ({ page, app }, testInfo) => {
    test.setTimeout(120_000);
    if (lang === "en") {
      await page.context().addCookies([{ name: "lang", value: "en", url: app.baseUrl }]);
    }
    await page.goto("/", { waitUntil: "load", timeout: 15000 });
    // The home page's empty #resultados is intentionally hidden before a
    // search. This regression mounts its own real-listing consumers, so the
    // genuine readiness boundary is the server-supplied native module URL.
    await page.waitForFunction(() => window.SANA_STATIC &&
      window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
    await page.evaluate((rows) => {
      window.__FIT_ROWS_ES = rows.es;
      window.__FIT_ROWS_EN = rows.en;
    }, { es: ROWS_ES, en: ROWS_EN });

    if (lang === "en") {
      const english = await page.evaluate(() => ({
        language: document.documentElement.lang,
        next: window.SANA_I18N?.catalog?.["listing.col.proximo"],
        book: window.SANA_I18N?.catalog?.["listing.book_verb"],
        more: window.SANA_I18N?.catalog?.["listing.more_times"],
      }));
      expect(english, "English rows must use the real active English catalog, not Spanish fallbacks").toEqual({
        language: "en", next: "Next availability", book: "Book", more: "More times",
      });
    }

    const failures = [];
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
      // Reload at the actual viewport. This exercises the same CSS media
      // query branch a visitor receives, rather than reusing the initial
      // desktop page after a resize.
      await page.reload({ waitUntil: "load", timeout: 15000 });
      await page.waitForFunction(() => window.SANA_STATIC &&
        window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
      await page.evaluate((rows) => {
        window.__FIT_ROWS_ES = rows.es;
        window.__FIT_ROWS_EN = rows.en;
      }, { es: ROWS_ES, en: ROWS_EN });
      await injectFitMounts(page, lang);
      await expect(page.locator("#fit-servicios .lst-table tbody tr").first()).toBeVisible({ timeout: 10000 });
      await expect(page.locator("#fit-servicios[data-listado]"),
        "render() must mark the injected mount as data-listado so the desktop breakout is exercised").toBeAttached();
      if (lang === "en") {
        const labels = page.locator("#fit-servicios");
        await expect(labels).toHaveText(/Book/, { useInnerText: true });
        await expect(labels).toHaveText(/More times/, { useInnerText: true });
        await expect(labels).not.toHaveText(/Sacar|Más horarios/, { useInnerText: true });
        if (width >= 1024) {
          await expect(page.locator("#fit-servicios .lst-col-proximo").first())
            .toHaveText(/next availability/i, { useInnerText: true });
        }
      }
      const probe = await probeFit(page, lang);
      await saveShot(testInfo, page, path.join(QA_DIR, `listing-fit-${lang}-${width}.png`), { fullPage: true });
      if (width === 390 || width === 1280) {
        await saveShot(testInfo, page.locator("#fit-servicios"),
          path.join(QA_DIR, `listing-fit-services-${lang}-${width}.png`));
        await saveShot(testInfo, page.locator("#fit-medicos"),
          path.join(QA_DIR, `listing-fit-doctors-${lang}-${width}.png`));
      }
      if (width <= 768) {
        // The comma is MEASURED on every card of both mounts (usability round
        // 26): a piece shows a comma before it exactly when it stands on the
        // line of the piece before; no piece ends in a comma of its own, so no
        // line ends in one and none begins with one.
        const commas = await page.evaluate(() => {
          const out = { shown: 0, opened: 0, wrong: [] };
          for (const tr of document.querySelectorAll("#fit-servicios .lst-table tbody tr,#fit-medicos .lst-table tbody tr")) {
            let before = null;
            for (const td of tr.children) {
              const boxes = [...td.getClientRects()].filter((b) => b.width > 0);
              if (!boxes.length) continue;
              if (before && td.matches("td.lst-td-sub,td.lst-col-orden")) {
                const a = boxes[0];
                const b = before.box;
                const sameLine = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) >= 4 && b.right <= a.left + 1;
                const mine = getComputedStyle(td, "::before").content.includes(",");
                const theirs = getComputedStyle(before.td, "::after").content.includes(",");
                if (mine) out.shown += 1;
                if (!sameLine) out.opened += 1;
                if (theirs || (mine && !sameLine)) {
                  out.wrong.push((before.td.innerText + " | " + td.innerText).replace(/\s+/g, " ").slice(0, 90));
                }
              }
              before = { td, box: boxes[boxes.length - 1] };
            }
          }
          return out;
        });
        if (commas.wrong.length || !commas.shown || !commas.opened) {
          failures.push(`width ${width}: a comma ends or opens a line, or the probe saw no wrapped piece (${JSON.stringify(commas)})`);
        }
      }
      if (width <= 390 && lang === "es") {
        // «Servicio, Centro, Con orden»: no separator mark (2026-12-01); the
        // comma belongs to the piece after it and only on the line of the
        // piece before (round 26), the center never splits, a wrapped piece
        // starts at the card's edge.
        const line = await page.evaluate(() => {
          const tr = document.querySelector('#fit-servicios tr[data-href="/service/fit-6"]');
          const edge = tr.getBoundingClientRect().left + parseFloat(getComputedStyle(tr).paddingLeft);
          const nombre = tr.querySelector("td.lst-col-nombre");
          const centro = tr.querySelector("td.lst-col-centro .lst-name");
          const orden = tr.querySelector("td.lst-col-orden");
          const nameLines = [...nombre.getClientRects()];
          const c = centro.getBoundingClientRect();
          const o = orden.getBoundingClientRect();
          return {
            centerLines: centro.getClientRects().length,
            centerAtEdgeOrAfterName: Math.round(c.left - edge) === 0 ||
              Math.abs(c.top - nameLines[nameLines.length - 1].top) < 8,
            ordenAtEdgeOrAfterCenter: Math.round(o.left - edge) === 0 || o.left >= c.right,
            nameAfter: getComputedStyle(nombre, "::after").content,
            rowClips: getComputedStyle(tr).overflowX,
            // the clip edge is the padding edge: 4px of room for the focus
            // ring, taken back by the list box's margin so the text keeps
            // the column's edge; a wider padding would show a wrapped
            // piece's comma (its ink ends 6px left of the piece) at the
            // start of its line before the line-fit pass marks it
            rowPadLeft: parseFloat(getComputedStyle(tr).paddingLeft),
            rowMarginLeft: parseFloat(getComputedStyle(tr.closest(".lst-scroll")).marginLeft),
          };
        });
        if (line.centerLines !== 1 || !line.centerAtEdgeOrAfterName || !line.ordenAtEdgeOrAfterCenter ||
            line.nameAfter !== "none" ||
            line.rowClips !== "clip" || line.rowPadLeft !== 4 || line.rowMarginLeft !== -4) {
          failures.push(`width ${width}: service line is not «Servicio, Centro, Con orden» from one edge (${JSON.stringify(line)})`);
        }
      }
      if (probe.pageHOverflow > 1) {
        failures.push(`width ${width}: page scrolls sideways by ${probe.pageHOverflow}px`);
      }
      for (const row of probe.internal) {
        failures.push(`width ${width}: #${row.mount} overflows .lst-scroll internally by ${row.over}px`);
      }
      for (const row of probe.bad) {
        failures.push(`width ${width}: .${row.cls} in #${row.mount}: ${row.what}`);
      }
      for (const avatar of probe.avatars) {
        if (avatar.display !== "inline-flex" || avatar.avatarRight > avatar.nameLeft) {
          failures.push(`width ${width}: doctor avatar is not beside its name (${JSON.stringify(avatar)})`);
        }
        if (avatar.stacked && avatar.copyBottom > avatar.actionTop + 1) {
          failures.push(`width ${width}: booking action overlaps doctor identity/specialty (${JSON.stringify(avatar)})`);
        }
      }
      if (width >= 1024) {
        // One visible chat control at a time: the nav button when the full menu
        // fits (the launcher yields to it), the floating launcher in the burger layouts.
        const launcher = page.locator("#stz-chat-launcher");
        await ((await launcher.isVisible()) ? launcher : page.locator('[data-nav-accion="abrir-chat"]:visible').first()).click();
        await page.waitForFunction(() => document.body.classList.contains("stzc-chat-open"));
        // The page narrows with a 160ms width transition; measure the
        // layout it settles on, not a frame in the middle of the slide (plus
        // two frames for the listing's resize observers to re-lay it out).
        // A transition cancelled by a newer one rejects its `finished`
        // (AbortError): wait until none is running at all.
        await page.evaluate(async () => {
          for (;;) {
            const running = document.getAnimations().filter((a) =>
              a instanceof CSSTransition && a.playState === "running");
            if (!running.length) break;
            await Promise.all(running.map((a) => a.finished.catch(() => {})));
          }
          await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)));
        });
        const split = await probeFit(page, lang);
        expect(split.internal, `chat-open ${lang}/${width}: internal overflow`).toEqual([]);
        expect(split.bad, `chat-open ${lang}/${width}: clipped data/actions`).toEqual([]);
        expect(split.pageHOverflow).toBe(0);
        for (const row of split.avatars) {
          expect(!row.stacked || row.copyBottom <= row.actionTop + 1,
            `chat-open ${lang}/${width}: booking overlaps specialty`).toBe(true);
        }
        await page.locator("#stz-chat-panel .stzc-close").click();
      }
    }
    expect(failures,
      "long names must fit inside the listing at every width (nothing clipped, scrolled away or truncated)").toEqual([]);
  });
}

// The keyboard walk (the product owner's hub, 2026-11-16): Tab through the
// rows of both tables; every stop shows the shared ring — 2px solid in the
// accent, 2px off the control — whole: no ancestor that clips on an axis cuts
// it, and the viewport doesn't either. A phone row clips sideways (the hanging
// «·»), so its 4px of padding is the ring's room.
async function focusRing(page) {
  return page.evaluate(() => {
    const el = document.activeElement;
    if (!el || !el.closest(".lst-table")) return null;
    const cs = getComputedStyle(el);
    const probe = document.createElement("i");
    probe.style.color = "var(--accent)";
    document.body.appendChild(probe);
    const accent = getComputedStyle(probe).color;
    probe.remove();
    const out = parseFloat(cs.outlineWidth) + parseFloat(cs.outlineOffset);
    const r = el.getBoundingClientRect();
    const ring = { left: r.left - out, right: r.right + out, top: r.top - out, bottom: r.bottom + out };
    const cuts = [];
    const vw = document.documentElement.clientWidth;
    if (ring.left < -0.5 || ring.right > vw + 0.5) cuts.push(`viewport ${Math.round(ring.left)}..${Math.round(ring.right)} of ${vw}`);
    for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
      const s = getComputedStyle(a);
      const b = a.getBoundingClientRect();
      const box = {
        left: b.left + parseFloat(s.borderLeftWidth), right: b.right - parseFloat(s.borderRightWidth),
        top: b.top + parseFloat(s.borderTopWidth), bottom: b.bottom - parseFloat(s.borderBottomWidth),
      };
      const name = a.tagName.toLowerCase() + "." + String(a.className).split(" ")[0];
      if (s.overflowX !== "visible" && (ring.left < box.left - 0.5 || ring.right > box.right + 0.5)) {
        cuts.push(`${name} (${s.overflowX}) cuts it sideways by ${Math.round(Math.max(box.left - ring.left, ring.right - box.right) * 10) / 10}px`);
      }
      if (s.overflowY !== "visible" && (ring.top < box.top - 0.5 || ring.bottom > box.bottom + 0.5)) {
        cuts.push(`${name} (${s.overflowY}) cuts it vertically by ${Math.round(Math.max(box.top - ring.top, ring.bottom - box.bottom) * 10) / 10}px`);
      }
    }
    return {
      what: el.tagName.toLowerCase() + "." + String(el.className).split(" ")[0] + " «" + (el.textContent || "").trim().slice(0, 30) + "»",
      style: cs.outlineStyle + " " + cs.outlineWidth + " " + cs.outlineOffset,
      accent: cs.outlineColor === accent,
      cuts,
    };
  });
}

for (const width of [390, 1440]) {
  test(`keyboard focus ring in the list rows is whole at ${width}px`, async ({ page }, testInfo) => {
    test.setTimeout(60_000);
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    await page.goto("/", { waitUntil: "load", timeout: 15000 });
    await page.waitForFunction(() => window.SANA_STATIC &&
      window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
    await page.evaluate((rows) => {
      window.__FIT_ROWS_ES = rows.es;
      window.__FIT_ROWS_EN = rows.en;
    }, { es: ROWS_ES, en: ROWS_EN });
    await injectFitMounts(page, "es");
    await expect(page.locator("#fit-medicos-estudio .lst-table tbody tr").first()).toBeVisible({ timeout: 10000 });
    // start on the search box above the first table; Tab walks into the rows
    await page.locator("#fit-servicios .lst-search").focus();
    const stops = [];
    const failures = [];
    for (let i = 0; i < 60; i++) {
      await page.keyboard.press("Tab");
      const ring = await focusRing(page);
      if (!ring) continue;
      stops.push(ring.what);
      if (ring.style !== "solid 2px 2px" || !ring.accent) {
        failures.push(`${ring.what}: ring is «${ring.style}», accent ${ring.accent}`);
      }
      for (const cut of ring.cuts) failures.push(`${ring.what}: ${cut}`);
      if (stops.length === 6) {
        await saveShot(testInfo, page, path.join(QA_DIR, `listing-focus-${width}.png`));
      }
    }
    expect(stops.length, "Tab reaches the rows' links").toBeGreaterThanOrEqual(8);
    expect(failures, "the focus ring is drawn whole at every stop").toEqual([]);
  });
}

// Desktop (the product owner's hub, 2026-11-16): with room to spare, a place
// column is as wide as its longest name — «Área / y rehabilitación» must not
// break in two while the table leaves space on the right. Where the names
// cannot fit (the long-name rows above), the column wraps and nothing spills.
test("desktop: a place column takes its longest name on one line when the table has room", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "load", timeout: 15000 });
  await page.waitForFunction(() => window.SANA_STATIC &&
    window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
  await page.evaluate(async ({ tomorrow }) => {
    const mod = await import(window.SANA_STATIC["platform/listing.mjs"]);
    const el = document.createElement("div");
    el.className = "sec";
    el.id = "fit-areas";
    document.querySelector(".wrap").appendChild(el);
    const row = (i, area, centro) => ({
      nombre: "Servicio de prueba " + i, area, centro,
      proximo: { v: "", kind: "turno", dia: tomorrow, hora: "09:30", sort: "0" + tomorrow + "09:30" },
      href: "/service/fit-a" + i, turno_href: "/service/fit-a" + i + "/book",
      slot_href: "/service/fit-a" + i + "/book?slot=" + tomorrow + "T09:30",
      info_href: "/service/fit-a" + i + "/book?slots=1", centro_href: "/center/fit-a",
    });
    mod.render(el, {
      cols: ["servicio", "area", "centro", "proximo"],
      rows: [
        row(1, "Fisioterapia y rehabilitación motora", "Hospital"),
        row(2, "Clínica", "Centro de salud del barrio norte"),
        row(3, "Odontología", "Hospital"),
      ],
      options: { rowHref: "href" },
    });
  }, { tomorrow });
  await expect(page.locator("#fit-areas .lst-table tbody tr")).toHaveCount(3, { timeout: 10000 });
  await listingCssReady(page);
  await expect.poll(() => page.evaluate(() => {
    // lines of a cell's text: distinct tops of its text fragments
    const lines = (sel) => [...document.querySelectorAll(sel)].map((td) => {
      const range = document.createRange();
      range.selectNodeContents(td);
      const tops = [...range.getClientRects()].filter((r) => r.width > 0)
        .map((r) => r.top).sort((a, b) => a - b);
      return tops.filter((t, i) => i === 0 || t - tops[i - 1] > 8).length;
    });
    const sc = document.querySelector("#fit-areas .lst-scroll");
    const name = document.querySelector("#fit-areas tbody td.lst-col-nombre").getBoundingClientRect().width;
    return {
      area: lines("#fit-areas tbody td.lst-col-area").every((n) => n === 1),
      centro: lines("#fit-areas tbody td.lst-col-centro").every((n) => n === 1),
      fits: sc.scrollWidth <= sc.clientWidth + 1,
      nameFloor: name >= 12 * parseFloat(getComputedStyle(document.querySelector("#fit-areas .lst-table")).fontSize) - 1,
    };
  })).toEqual({ area: true, centro: true, fits: true, nameFloor: true });
});

test("desktop: a place column never wins its line by wrapping a neighbour", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "load", timeout: 15000 });
  await page.waitForFunction(() => window.SANA_STATIC &&
    window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
  // long place names in a box narrowed step by step
  await page.evaluate(async ({ tomorrow }) => {
    const mod = await import(window.SANA_STATIC["platform/listing.mjs"]);
    const el = document.createElement("div");
    el.className = "sec";
    el.id = "fit-squeeze";
    el.style.width = "720px";
    document.querySelector(".wrap").appendChild(el);
    const row = (i, area, centro) => ({
      nombre: "Servicio " + i, area, centro,
      proximo: { v: "", kind: "turno", dia: tomorrow, hora: "09:30", sort: "0" + tomorrow + "09:30" },
      href: "/service/fit-s" + i, turno_href: "/service/fit-s" + i + "/book",
      slot_href: "/service/fit-s" + i + "/book?slot=" + tomorrow + "T09:30",
      info_href: "/service/fit-s" + i + "/book?slots=1", centro_href: "/center/fit-s",
    });
    mod.render(el, {
      cols: ["servicio", "area", "centro", "proximo"],
      rows: [
        row(1, "Fisioterapia y rehabilitación motora integral", "Centro de atención primaria del barrio norte"),
        row(2, "Clínica", "Hospital"),
      ],
      options: { rowHref: "href" },
    });
  }, { tomorrow });
  await expect(page.locator("#fit-squeeze .lst-table tbody tr")).toHaveCount(2, { timeout: 10000 });
  await listingCssReady(page);
  // at every box width, after the fit's frame: no other cell's text is
  // taller with the classes the fit kept than with none of them, and the
  // table fits its box
  const bad = [];
  // from 700: the booking button never wraps (ui review 2026-12-02), so its
  // row (button + «Más horarios», 342px) plus the longest words of the two
  // text columns needs about 670px; narrower boxes scroll, they never clip
  for (const w of [720, 800, 850, 900, 960, 1040, 1120]) {
    const r = await page.evaluate((w) => new Promise((done) => {
      document.querySelector("#fit-squeeze").style.width = w + "px";
      requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(() => {
        const tbl = document.querySelector("#fit-squeeze .lst-table");
        const cells = [...tbl.querySelectorAll("tbody td:not(.lst-col-area):not(.lst-col-centro):not(.lst-col-lugar)")];
        const range = document.createRange();
        const heights = () => cells.map((td) => { range.selectNodeContents(td); return range.getBoundingClientRect().height; });
        const kept = ["area", "centro", "lugar"].filter((c) => tbl.classList.contains("lst-nw-" + c));
        const withFit = heights();
        kept.forEach((c) => tbl.classList.remove("lst-nw-" + c));
        const without = heights();
        kept.forEach((c) => tbl.classList.add("lst-nw-" + c));
        const sc = tbl.parentNode;
        done({ w, noneGrew: withFit.every((h, i) => h <= without[i] + 1), fits: sc.scrollWidth <= sc.clientWidth + 1 });
      })));
    }), w);
    if (!r.noneGrew || !r.fits) bad.push(r);
  }
  expect(bad).toEqual([]);
});

// pinamar's CAPS Ostende at 1440 (2026-11-17): «Traumatología y
// kinesiología» on one line lacked 8px with 13px gutters, so the área kept
// two lines beside an almost empty Centro. Every table has the doctor
// table's 10px gutters since the same evening — the table's own, not a class
// measured after the first paint (that one moved the server's rows) — and
// a place gets its line exactly while the table fits its box with them.
test("desktop: every table has 10px gutters and a place gets its line exactly while it fits", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "load", timeout: 15000 });
  await page.waitForFunction(() => window.SANA_STATIC &&
    window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
  await page.evaluate(async () => {
    const mod = await import(window.SANA_STATIC["platform/listing.mjs"]);
    const el = document.createElement("div");
    el.className = "sec";
    el.id = "fit-gutters";
    document.querySelector(".wrap").appendChild(el);
    // one-word names: no other cell can wrap, only the place's gutters decide
    mod.render(el, {
      cols: ["servicio", "area"],
      rows: [
        { nombre: "Kinesiología", area: "Traumatología y kinesiología", href: "/service/fit-t1" },
        // (one value in every row collapses the column)
        { nombre: "Fonoaudiología", area: "Clínica", href: "/service/fit-t2" },
      ],
      options: { rowHref: "href" },
    });
  });
  await expect(page.locator("#fit-gutters .lst-table tbody tr")).toHaveCount(2, { timeout: 10000 });
  await listingCssReady(page);
  // a web font landing after the measure would move every width below
  await page.evaluate(() => document.fonts.ready);
  // the gutters: 10px on the column headers and the cells, whatever the classes
  const gutters = () => page.evaluate(() => {
    const tbl = document.querySelector("#fit-gutters .lst-table");
    return [...tbl.querySelectorAll("thead th, tbody td")].flatMap((c) => {
      const s = getComputedStyle(c);
      return [s.paddingLeft, s.paddingRight];
    }).filter((p) => p !== "10px");
  });
  expect(await gutters()).toEqual([]);
  // the table's narrowest width with the place on one line
  const usual = await page.evaluate(() => {
    const el = document.querySelector("#fit-gutters");
    const tbl = el.querySelector(".lst-table");
    const keep = tbl.className;
    tbl.style.width = "min-content";
    tbl.classList.add("lst-nw-area");
    const w = tbl.getBoundingClientRect().width;
    tbl.className = keep;
    tbl.style.width = "";
    return w;
  });
  // the box at that width (plus what lies between it and the table, none in
  // this page), then a few pixels short of it
  const box = (width) => page.evaluate((width) => {
    const el = document.querySelector("#fit-gutters");
    const tbl = el.querySelector(".lst-table");
    el.style.width = Math.ceil(width + el.getBoundingClientRect().width - tbl.parentNode.clientWidth) + "px";
  }, width);
  const state = () => page.evaluate(() => {
    const tbl = document.querySelector("#fit-gutters .lst-table");
    const lines = [...tbl.querySelectorAll("tbody td.lst-col-area")].map((td) => {
      const range = document.createRange();
      range.selectNodeContents(td);
      return new Set([...range.getClientRects()].filter((r) => r.width > 2).map((r) => Math.round(r.top))).size;
    });
    const sc = tbl.parentNode;
    return { nw: tbl.classList.contains("lst-nw-area"), oneLine: lines.every((n) => n === 1),
      fits: sc.scrollWidth <= sc.clientWidth + 1 };
  });
  await box(usual);
  await expect.poll(state).toEqual({ nw: true, oneLine: true, fits: true });
  // a few pixels short: the class goes and the table stays in its box (the
  // browser may still set the place on one line once the name's floor goes)
  await box(usual - 8);
  await expect.poll(() => state().then(({ nw, fits }) => ({ nw, fits }))).toEqual({ nw: false, fits: true });
  expect(await gutters()).toEqual([]);
});

// The defect (pk4, 2026-11-17): drawn before listing.css landed, the long-name tables
// kept lst-nw-centro measured on the browser's default table and spilled 300–500px
// past the box once styled; nothing measured again at the same width. A one-line
// class never stays on a table wider than its box — not after the sheet lands, not
// when something sets it later.
test("desktop: a table wider than its box never keeps a place's one-line class", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/", { waitUntil: "load", timeout: 15000 });
  await page.waitForFunction(() => window.SANA_STATIC &&
    window.SANA_STATIC["platform/listing.mjs"], null, { timeout: 15000 });
  await page.evaluate((rows) => {
    window.__FIT_ROWS_ES = rows.es;
    window.__FIT_ROWS_EN = rows.en;
  }, { es: ROWS_ES, en: ROWS_EN });
  await injectFitMounts(page, "es");
  const spilling = () => page.evaluate(() =>
    [...document.querySelectorAll(".sec[id^=fit] .lst-table")]
      .filter((tbl) => /\blst-nw-/.test(tbl.className) &&
        tbl.parentNode.scrollWidth > tbl.parentNode.clientWidth + 1)
      .map((tbl) => tbl.closest(".sec").id + " " + tbl.parentNode.scrollWidth + "/" + tbl.parentNode.clientWidth));
  await expect.poll(spilling, { timeout: 3000 }).toEqual([]);
  // a class set on the styled table that pushes it out of its box comes off by itself
  const forced = await page.evaluate(() => {
    const tbl = document.querySelector("#fit-medicos .lst-table");
    tbl.classList.add("lst-nw-centro");
    return tbl.parentNode.scrollWidth - tbl.parentNode.clientWidth;
  });
  expect(forced, "the long centers spill on one line").toBeGreaterThan(1);
  await expect.poll(spilling, { timeout: 3000 }).toEqual([]);
});
