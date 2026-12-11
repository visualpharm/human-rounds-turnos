// The public catalog listings' first-paint contract, shared by the specs that load a listing page
// with its module and every /api/ response held by gates: the layout-shift list stays empty while
// the page sits on the server markup, after the module mounts with the data still held (every
// listing slot kept the server's table, `data-ssr-match="1"`), and after the data lands.
// Used by catalog-listing-layout-shift.spec.mjs (every catalog page, six widths) and
// catalog-listing-no-slots-today.spec.mjs (the same pages with no slot left today).
import { expect, holdsFor, holdGate } from "./fixtures.mjs";

const DRAWN = "[data-listado] .lst-body, [data-listado] .lst-empty, [data-tiles] .tile";
const MODULE = /\/static\/platform\/(listing|tiles)\.[a-f0-9]{8}\.mjs$/;

// A page named by `path`, or the first `prefix` link of `from` whose server markup has a listing.
export async function resolveCatalogPath(request, base, target) {
  if (target.path) return target.path;
  const { from, prefix } = target.find;
  const html = await (await request.get(base + from)).text();
  const hrefs = [...new Set(Array.from(html.matchAll(/href="([^"?#]+)"/g), (m) => m[1]))]
    .filter((href) => href.startsWith(prefix));
  for (const href of hrefs) {
    const page = await (await request.get(base + href)).text();
    if (page.includes("data-listado")) return href;
  }
  throw new Error(`no ${prefix}* page with a listing linked from ${from}`);
}

export async function expectNoListingShift({ page, cleanup, url, viewport }) {
  const module = holdGate(cleanup);
  const data = holdGate(cleanup);
  let moduleAsked = false;
  await page.route(MODULE, async (route) => {
    moduleAsked = true;
    await module.held;
    await route.continue();
  });
  await page.route((u) => u.pathname.startsWith("/api/"), async (route) => {
    await data.held;
    await route.continue();
  });
  await page.setViewportSize(viewport);
  await page.addInitScript(() => {
    window.__catalogShifts = [];
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) {
        if (entry.hadRecentInput) continue;
        window.__catalogShifts.push({
          value: +entry.value.toFixed(4),
          moved: Array.from(entry.sources || [], (source) => {
            const node = source.node;
            const name = node?.id ? `#${node.id}` : (node?.tagName || "#text").toLowerCase() +
              (typeof node?.className === "string" && node.className ? "." + node.className.trim().split(/\s+/).join(".") : "");
            return `${name} y${Math.round(source.previousRect.top)}->${Math.round(source.currentRect.top)}`;
          }),
        });
      }
    }).observe({ type: "layout-shift", buffered: true });
  });
  const shifts = () => page.evaluate(() => window.__catalogShifts);
  const none = async (phase) => {
    await holdsFor(async () => {
      const list = await shifts();
      expect(list, `${phase}: the page moved: ${JSON.stringify(list)}`).toEqual([]);
    }, { during: 500 });
  };

  // A module script holds DOMContentLoaded, so the navigation waits only for the response.
  await page.goto(url, { waitUntil: "commit", timeout: 30_000 });
  await expect(page.locator("footer.site")).toBeAttached({ timeout: 10_000 });
  await expect.poll(() => moduleAsked, { message: "the page loads a listing or tiles module" }).toBe(true);
  await none("server markup, scripts held");

  module.release();
  await page.waitForLoadState("load");
  await none("module mounted, data held");
  // Every listing slot kept the server's table: the module's own markup agreed with it.
  await expect(page.locator('[data-listado] .lst-slot:not([data-ssr-match="1"])')).toHaveCount(0);

  data.release();
  await expect(page.locator(DRAWN).first()).toBeAttached({ timeout: 15_000 });
  await none("data landed, list drawn");
}
