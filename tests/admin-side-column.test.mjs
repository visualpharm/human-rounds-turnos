// The panel's side column is ONE component with ONE text size (the product
// owner, 2026-11-29: «make the whole left column one font size … a normal
// design»). Every role renders the same aside from the same loop; every
// sidebar rule declares 14px (desktop) or 16px (the phone's drawer and bar),
// the unread pill alone 12px; the foot holds «Novedades» and Account, which
// prints the person's name; sign-out lives on the Account page, never in the
// column. Rendered per role: tests/test_admin_side_column.py; geometry:
// tests/e2e/admin-navigation-responsive.spec.mjs, admin-doctor-tabs.spec.mjs.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const read = (rel) => readFileSync(join(ROOT, rel), "utf8");
const BASE = read("templates/admin/base.html");
const ACCOUNT = read("templates/admin/account.html");
const CSS = read("static/root/admin-direct.css").replace(/\/\*[\s\S]*?\*\//g, " ");

// The column's markup: from the doctor's short words to the end of the aside.
const COLUMN = BASE.slice(BASE.indexOf("{% set tab_shorts"), BASE.indexOf("</aside>"));

// Flat rules (a media query's own header never matches: it has no body of its own).
function rules(css) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css))) out.push({ sel: m[1].trim(), body: m[2] });
  return out;
}

const SIDE = /\.adm5-(side|nav|brand|menu|drawer|list|foot|badge|close|scrim|avatar)\b/;
// The one size that is not the column's: the unread pill.
const SMALL_ALLOWED = new Map([[".adm5-badge", "12px"]]);

test("one aside for every role, one loop over the screens, no role-specific copy", () => {
  assert.equal((BASE.match(/<aside\b/g) || []).length, 1);
  assert.match(BASE, /<aside class="adm5-side" aria-label=/);
  assert.equal((COLUMN.match(/\{% for item in nav_items\b/g) || []).length, 1, "one loop over the list");
  assert.equal((COLUMN.match(/data-nav="\{\{ item\.id \}\}"/g) || []).length, 3, "list entry, Account, Novedades");
  // The role chooses only the doctor's one-word labels, never a second markup.
  assert.equal((COLUMN.match(/screen_rol\(\)/g) || []).length, 1);
  assert.doesNotMatch(COLUMN, /nav_tabs|adm5-side--tabs|adm5-tab-|standalone/);
  assert.doesNotMatch(BASE, /\.adm5-side--tabs|placeFooter/);
});

test("every sidebar rule declares 14px or 16px, the unread pill alone 12px", () => {
  const sized = rules(CSS).filter((r) => SIDE.test(r.sel) && /(^|;|\s)font(-size)?:/.test(r.body));
  assert.ok(sized.length >= 3, "the column's own sizes are found");
  const wrong = [];
  for (const r of sized) {
    const sizes = [...r.body.matchAll(/(?:^|;|\s)font-size:([^;]+)/g)].map((m) => m[1].trim());
    if (/(?:^|;|\s)font:/.test(r.body)) wrong.push(r.sel + " uses the font shorthand");
    for (const size of sizes) {
      const allowed = SMALL_ALLOWED.get(r.sel);
      if (size === "14px" || size === "16px" || size === allowed) continue;
      wrong.push(r.sel + " font-size:" + size);
    }
  }
  assert.deepEqual(wrong, [], "one text size in the side column");
  // The column sets 14/20 once, the phone 16/24 once; the pill keeps its 12px.
  assert.match(CSS, /\.adm5-side\{[^}]*font-size:14px;line-height:20px;\}/);
  assert.match(CSS, /\.adm5-drawer\{[^}]*font-size:16px;line-height:24px;\}/);
  assert.match(CSS, /\.adm5-badge\{[^}]*font-size:12px;font-weight:700;/);
  assert.equal((CSS.match(/^\s*\.adm5-brand::before\{/gm) || []).length, 1, "the logo is 24px at every width");
});

test("no sign-out in the column: the Account page header renders #adm-logout", () => {
  assert.doesNotMatch(BASE, /adm-logout|nav_footer|adm-nav-footer/);
  assert.doesNotMatch(ACCOUNT, /nav_footer|adm-nav-footer|adm-account-more/);
  assert.match(ACCOUNT, /\{% block title_band %\}\s*\{% if portal_logout is none or portal_logout %\}\s*<button class="btn adm-title-action adm-logout" id="adm-logout"/);
  assert.match(ACCOUNT, /<p class="adm-2fa-note" id="adm-2fa-note" hidden><\/p>/);
  assert.doesNotMatch(CSS, /\.adm5-side \.adm-logout|\.adm-account-more|adm5-foot-line/);
});

test("the foot holds Novedades and Account, and Account prints the person's name", () => {
  assert.match(COLUMN, /\{% set foot_ids = \['novedades', 'cuenta'\] %\}/);
  assert.match(COLUMN, /\{% set off_ids = \['opinion'\] %\}/);
  assert.match(COLUMN, /\{% for item in nav_items if item\.id not in foot_ids and item\.id not in off_ids %\}/);
  const foot = COLUMN.slice(COLUMN.indexOf('<div class="adm5-foot">'));
  assert.ok(foot.indexOf("</nav>") > 0, "the foot closes the nav, after the list");
  assert.match(foot, /\{% set who = staff_name\(\) %\}\{% set photo = staff_photo_style\(\) %\}/);
  assert.match(foot, /<span class="adm5-nav-label">\{\{ who or item\.label \}\}<\/span>/);
  assert.match(foot, /aria-label="\{\{ t\('admin\.shell\.nav\.account_aria', 'Cuenta: \{name\}', name=who\) \}\}"/);
  assert.match(foot, /<span class="adm5-avatar" style="\{\{ photo \}\}" aria-hidden="true"><\/span>/);
  assert.match(foot, /<span class="adm5-avatar adm5-avatar--icon" aria-hidden="true"><\/span>/);
  assert.match(foot, /\{\{ item\.label \}\}<\/span>\{\{ news_badge\(\) \}\}<\/a>/);
  // pinned: the list scrolls, the foot never does
  assert.match(CSS, /\.adm5-list\{flex:1 1 auto;min-height:0;overflow-y:auto;padding:0 8px 8px;\}/);
  assert.match(CSS, /\.adm5-foot\{flex:none;padding:8px;border-top:1px solid var\(--border\);\}/);
  for (const lang of ["es", "en"]) {
    const cat = JSON.parse(read(`locales/${lang}/admin.shell.json`));
    for (const key of ["admin.shell.nav.account_aria", "admin.shell.nav.close_menu", "admin.shell.nav.menu"]) {
      assert.ok(cat[key], `${lang} has ${key}`);
    }
  }
});

test("the phone's drawer is a modal the page cannot scroll behind", () => {
  assert.match(COLUMN, /<summary aria-controls="adm5-drawer">/);
  assert.match(COLUMN, /<div class="adm5-drawer" id="adm5-drawer"/);
  assert.match(COLUMN, /<button class="adm5-close hr-x" type="button" data-modal-close/);
  assert.match(COLUMN, /drawer\.setAttribute\("aria-modal", "true"\)/);
  assert.match(COLUMN, /button\.setAttribute\("aria-expanded"/);
  assert.match(COLUMN, /el\.setAttribute\("inert", ""\)/);
  assert.match(CSS, /html\.adm5-drawer-open,html\.adm5-drawer-open body\{overflow:hidden;\}/);
  assert.match(CSS, /\.adm5-drawer\{position:fixed;top:0;bottom:0;left:0;z-index:1001;width:300px;max-width:84vw;/);
});
