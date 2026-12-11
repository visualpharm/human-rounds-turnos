// A side menu stays whole in its place while the page scrolls (the product
// owner, 2026-11-29): ONE shared rule, `.side-menu` in human-rounds.css, that
// sticks the menu right below the sticky site bar. The account's rail had its
// own `top:24px` and slid halfway under the bar.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");

test("the shared rule sticks a side menu below the site bar and lets it scroll inside itself", () => {
  const css = read("static/root/human-rounds.css");
  const at = css.indexOf(".side-menu{");
  assert.ok(at > 0, "human-rounds.css holds the .side-menu rule");
  const rule = css.slice(at, css.indexOf("}", at));
  assert.ok(rule.includes("position:sticky"));
  assert.ok(rule.includes("top:calc(var(--stznav-h,69px) + 16px)"), "below the bar, never a bare pixel offset");
  assert.ok(rule.includes("max-height:calc(100dvh - var(--stznav-h,69px) - 32px)"));
  assert.ok(rule.includes("overflow-y:auto"));
  // only where the menu is a side column
  const media = css.lastIndexOf("@media", at);
  assert.ok(css.slice(media, at).includes("min-width:901px"));
});

test("the account's rail takes the shared rule, in the first paint and in the mounted page", () => {
  const tpl = read("templates/account.html");
  const mod = read("static/platform/account.mjs");
  assert.ok(tpl.includes('<aside class="rail side-menu">'));
  assert.ok(mod.includes('<aside class="rail side-menu">'));
  const own = tpl.slice(tpl.indexOf("  .rail{"), tpl.indexOf("}", tpl.indexOf("  .rail{")));
  assert.ok(!own.includes("sticky") && !own.includes("top:"), "no sticky offset of its own");
});

test("no page of the patient site sticks a side column with an offset of its own", () => {
  // The bar is sticky at 0 with z-index 20: a side column sticky at a small
  // pixel `top` slides under it. Templates and platform modules only name
  // `.side-menu`; a new sticky side column joins the shared rule.
  const offenders = [];
  const scan = (dir) => {
    for (const entry of fs.readdirSync(path.join(ROOT, dir), { withFileTypes: true })) {
      const rel = path.join(dir, entry.name);
      if (entry.isDirectory()) { scan(rel); continue; }
      if (!/\.(html|mjs|js|css)$/.test(entry.name) || /admin|screen-shot/.test(rel)) continue;
      const src = read(rel);
      for (const m of src.matchAll(/position:\s*sticky;\s*top:\s*(\d+)px/g)) {
        if (Number(m[1]) > 0) offenders.push(rel + ": top " + m[1] + "px");
      }
    }
  };
  ["templates", "static/platform", "static/root"].forEach(scan);
  // Not a side column: the home page's search row (`.searchbar`), a full-width
  // row with its own decision. Nothing else may join this list.
  const KNOWN = ["templates/index.html: top 10px"];
  assert.deepEqual(offenders.filter((o) => !KNOWN.includes(o)), []);
});
