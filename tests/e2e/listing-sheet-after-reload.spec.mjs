// The listing sheet stays applied after a reload and on a second listing page
// (2026-11-18). The chat widget wraps the page in #stzc-page with atomic
// moves; Chrome dropped the sheet of the moved `<link data-lst-css>` once it
// was already in from the cache, and every public list drew as a bare table:
// the time and «Más horarios» ran together as one line of text. No route
// here on purpose: a routed page skips the HTTP cache, and the cache is the
// condition of the bug.
import { test, expect } from "./lib/fixtures.mjs";

test.use({ appOptions: { dbName: "sana_turnos_test_e2e_listing_sheet_after_reload" } });

// Every visible pair is laid out by the listing sheet, and the sheet is one
// of the document's active sheets.
const styled = (page) => page.evaluate(() => {
  const cells = [...document.querySelectorAll(".lst-timecell")].filter((c) => c.offsetParent);
  const links = [...document.querySelectorAll("link[data-lst-css]")];
  const active = new Set([...document.styleSheets].map((s) => s.ownerNode));
  return {
    cells: cells.length,
    unstyled: cells.filter((c) => !getComputedStyle(c).display.includes("flex")).length,
    inactive: links.filter((l) => !active.has(l)).length,
    wrapped: !!document.getElementById("stzc-page"),
  };
});

for (const width of [1440, 390]) {
  test(`the listing sheet survives a reload and a second listing page at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: width < 500 ? 844 : 900 });
    const visits = [
      ["/doctors", "first visit"],
      ["/doctors", "reload"],
      ["/d/trauma-kine", "second listing page, sheet from the cache"],
    ];
    for (const [path, how] of visits) {
      if (how === "reload") await page.reload({ waitUntil: "load" });
      else await page.goto(path, { waitUntil: "load" });
      await expect(page.locator("#stzc-page"), `${path} ${how}: the chat widget wraps the page`).toBeAttached();
      await expect.poll(() => styled(page), { message: `${path} ${how}`, timeout: 10_000 })
        .toMatchObject({ unstyled: 0, inactive: 0 });
      const s = await styled(page);
      expect(s.cells, `${path} ${how}: pairs on the page`).toBeGreaterThan(0);
    }
  });
}
