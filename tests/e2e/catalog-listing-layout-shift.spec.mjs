// The public catalog listings (/doctors, /centers, center and area pages) keep their height while the
// page's scripts and data arrive late. The server draws the listing's own table (the same markup
// listing.mjs would build, site_listing_render.py, at every width) and links its stylesheet, so
// the page is complete before any script runs; listing.mjs adopts that slot and, when its own
// markup agrees (`data-ssr-match="1"`), keeps the DOM. The centers mosaic (tiles.mjs) still
// reserves its height in site_shell.py ([data-tiles]:not(:has(.tile))). Before 2026-11-17 the
// server painted a plain list of links inside a reserve of height, listing.mjs emptied it and
// drew the table afterwards (CLS 0.26 at 1280, 0.37 at 390 on the demo, 2026-11-10; the reserve
// itself was 151px short on the area pages, 2026-11-16).
//
// Deterministic: the listing/tiles module and every /api/ response are held by gates; the
// layout-shift list must stay empty while the page sits on the server markup, after the
// module mounts with the data still held, and after the data lands (lib/listing-shift.mjs).
// The same pages with no slot left today (every time cell «mañana», as every evening) →
// catalog-listing-no-slots-today.spec.mjs.
import { test, note } from "./lib/fixtures.mjs";
import { expectNoListingShift, resolveCatalogPath } from "./lib/listing-shift.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_catalog_listing_shift" } });

// There is no /services page: the services lists live on an area page (/d/<area>, services +
// doctors) and on a center page (/center/<slug>, doctors + services). Their first instance is
// discovered from the server markup of a page that links to it: /centers for a center, /doctors
// for an area (the home page dropped its specialties block on purpose, 2026-11-15).
const PAGES = [
  { path: "/doctors" },
  { path: "/centers" },
  { find: { from: "/centers", prefix: "/center/" } },
  // An area page with BOTH tables, services above doctors. The doctors list no longer links an area page (its
  // specialty cell opens the service, 2026-11-24), so the areas are named.
  { path: "/d/trauma-kine" },
  // An area page whose services make groups (2026-11-19): one section per group with sub-headings,
  // then «Otros servicios», every section drawn by the server the same as listing.mjs.
  { path: "/d/clinica" },
];
// 390 and 1280 as asked; 640 (one 4:3 column) and 820 (two columns) cover the
// mosaic's other two reserves; 1024 and 1100 are the widths where the table's
// columns trade places (the places column joins its line, the doctors' table
// takes the 10px margins).
const VIEWPORTS = [
  { width: 390, height: 844 },
  { width: 640, height: 900 },
  { width: 820, height: 1180 },
  { width: 1024, height: 768 },
  { width: 1100, height: 900 },
  { width: 1280, height: 900 },
];

for (const target of PAGES) {
  for (const viewport of VIEWPORTS) {
    const name = target.path || `${target.find.prefix}* (linked from ${target.find.from})`;
    test(`${name} keeps its height while the list and its data arrive late at ${viewport.width}px`, async ({ page, app, cleanup }, testInfo) => {
      const path = await resolveCatalogPath(page.request, app.baseUrl, target);
      await expectNoListingShift({ page, cleanup, url: `${app.baseUrl}${path}`, viewport });
      note(testInfo, `${path} ${viewport.width}px: no layout shift`);
    });
  }
}
