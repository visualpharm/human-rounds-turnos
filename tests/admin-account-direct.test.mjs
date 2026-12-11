import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { assertSharedShellContract } from "./shared-shell-contract.mjs";

// Supplementary source contract for native staff Account, its template, the
// shared shell's repair-state rules, and the Users self-row link.

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const JS = readFileSync(join(ROOT, "static/platform/admin-account.mjs"), "utf8");
const APP = readFileSync(join(ROOT, "static", "root", "admin-app.js"), "utf8");
const USERS = readFileSync(join(ROOT, "static", "platform", "admin-users.mjs"), "utf8");
const TEMPLATE = readFileSync(join(ROOT, "templates", "admin", "account.html"), "utf8");
const BASE = readFileSync(join(ROOT, "templates", "admin", "base.html"), "utf8");

test("direct Account state is the canonical query URL with real history", () => {
  assert.match(JS, /var DIRECT_PATH = "\/admin\/account";/);
  assert.match(JS, /var DIRECT_SETUP = DIRECT_PATH \+ "\?setup=2fa";/);
  assert.match(JS, /new URLSearchParams\(here && here\.search \? here\.search : ""\)/);
  assert.match(JS, /params\.getAll\("setup"\)/);
  // exactly one setup=2fa and no other key; anything else canonicalizes to bare
  assert.match(JS, /setup\.length === 1 && setup\[0\] === "2fa" && keys\.length === 1/);
  assert.match(JS, /history\.replaceState\(\{\}, "", canonical\)/);
  assert.match(JS, /history\.pushState\(\{\}, "", DIRECT_SETUP\)/);
  assert.match(JS, /listen\(win\(\), "popstate", onPopstate\)/);
  assert.match(JS, /export function mount\(host, options\)/);
  // Page lifetime (pagehide, persisted pageshow, readiness) is the shared
  // loader's: tests/screen-boot.test.mjs.
  assert.match(TEMPLATE, /import \{ bootScreen \} from "\{\{ static\('platform\/screen-boot\.mjs'\) \}\}"/);
  assert.match(TEMPLATE, /bootScreen\(\{/);
  assert.doesNotMatch(JS, /location\.hash|SanaAdminRouter|hashchange|#app/);
  assert.doesNotMatch(TEMPLATE, /location\.hash\s*=/);
});

test("the direct 2FA notice is a real link", () => {
  assert.match(JS, /function setupHref\(\) \{ return DIRECT_SETUP; \}/);
  assert.match(JS, /<a href="' \+ esc\(setupHref\(\)\) \+ '" class="adm-2fa-go">/);
  // direct reads the canonical state
  assert.match(JS, /function wantsSetup\(\)/);
});

test("direct session expiry is delegated to the response-aware shared boundary", () => {
  assert.match(JS, /Session\.confirmar\(r\.response, r\.json, current\)/);
  assert.match(JS, /dispose\.ready = dependencies\.then/);
  assert.match(JS, /getAttribute\("data-portal-logout"\)\) \|\| "\/admin\/login";/);
  assert.match(JS, /here\.assign\(target\)/);
  assert.match(JS, /fetch\("\/api\/admin\/logout", \{ method: "POST", credentials: "same-origin" \}\)/);
  assert.doesNotMatch(JS, /location\.hash|SanaAdminRouter|hashchange|#app/);
});

test("the direct template reuses the shared shell, legacy anchors and only its own controller", () => {
  assert.match(TEMPLATE, /extends "admin\/base.html"/);
  // The single #adm-h1 band is base.html's now (the shared-shell contract
  // below pins ownership + the child's own cohort).
  assert.doesNotMatch(TEMPLATE, /<h1\b/);
  assert.match(TEMPLATE, /<p class="adm-2fa-note" id="adm-2fa-note" hidden><\/p>/);
  // Sign-out is the page header's quiet action (the shared .adm-title-action
  // pattern), in the title band left of the triage bell — never a side-column row.
  assert.match(TEMPLATE, /\{% block title_band %\}\s*\{% if portal_logout is none or portal_logout %\}\s*<button class="btn adm-title-action adm-logout" id="adm-logout" type="button"\{% if portal_logout %\} data-portal-logout="\{\{ portal_logout \}\}"\{% endif %\}>\{\{ t\('admin\.shell\.logout', 'Sign out'\) \}\}<\/button>/);
  assert.doesNotMatch(TEMPLATE, /<span class="adm-icon" aria-hidden="true">logout<\/span>/);
  assert.doesNotMatch(TEMPLATE, /nav_footer|adm-account-more/);
  // the button's look is the shared .btn, never inline here
  assert.doesNotMatch(TEMPLATE, /#adm-logout\{/);
  assert.match(TEMPLATE, /id="sec-cuenta"/);
  assert.match(TEMPLATE, /current_user \| tojson/);
  const assets = ["platform/admin-account.mjs"];
  assertSharedShellContract(assert, TEMPLATE, assets);
  assert.match(JS, /importStatic\("platform\/passkeys\.mjs"\)/);
  assert.doesNotMatch(JS, /window\.SanaPasskeys/);
  assert.match(JS, /map\["platform\/admin-users\.mjs"\]/);
  assert.match(JS, /mod\.refresh\(\)/);
  assert.doesNotMatch(JS, /return import\(url\)\.then\(function \(mod\) \{[\s\S]*?mod\.refresh\(\)/,
    "optional Users refresh must not keep Email save disabled");
  assert.doesNotMatch(JS, /SanaUsers/);
  for (const forbidden of ["admin-app.js", "admin-users.js", "admin-table.js", "admin-router.js", "admin-sections.js"]) {
    assert.equal(TEMPLATE.includes(forbidden), false, `${forbidden} must not load on the account screen`);
  }
  // no invented dividers, cards or tabs: the controller's own sections only
  assert.doesNotMatch(TEMPLATE, /<hr\b|border-top|border-bottom|class="card|role="tab/);
});

test("the shared shell hides non-repair links for an expired-2FA session and keeps Account and Sign out", () => {
  const CSS = readFileSync(join(ROOT, "static", "root", "admin-direct.css"), "utf8");
  // The whole list goes, and in the foot only Account stays.
  assert.doesNotMatch(BASE, /nav_footer|adm-nav-footer|adm-logout/);
  assert.match(CSS, /body\.adm-2fa-required \.adm5-list\{display:none;\}/);
  assert.match(CSS, /body\.adm-2fa-required \.adm5-nav a:not\(\[data-nav=cuenta\]\)\{display:none;\}/);
  // the menu button never counts news the locked menu cannot open
  assert.match(CSS, /body\.adm-2fa-required \.adm5-menu>summary \.adm5-badge\{display:none;\}/);
  // the sign-out button lives in the Account page header, outside .adm5-nav,
  // so the lock never reaches it; and it keeps the header's 44px target
  assert.match(TEMPLATE, /\{% block title_band %\}[\s\S]*id="adm-logout"/);
  assert.match(CSS, /\.adm5-main \.adm-h1row>\.btn\.adm-title-action\{min-height:44px/);
  assert.doesNotMatch(CSS, /\.adm5-side \.adm-logout|\.adm-account-more/);
});

test("every Account action has a 44px touch target on both shells", () => {
  assert.match(JS, /#sec-cuenta \.btn\{min-width:44px;min-height:44px;box-sizing:border-box;justify-content:center;\}/);
});

test("the shared 2FA setup scales the QR and shows novice instructions plus the manual key", () => {
  assert.match(JS, /\.acct-qr svg\{display:block;width:100%;height:auto;aspect-ratio:1;\}/);
  assert.match(JS, /<ol class="acct-steps">/);
  assert.match(JS, /Instalá Google Authenticator en tu teléfono:/);
  assert.match(JS, /var GA_PLAY_URL = "https:\/\/play\.google\.com\/store\/apps\/details\?id=com\.google\.android\.apps\.authenticator2";/);
  assert.match(JS, /var GA_APPSTORE_URL = "https:\/\/apps\.apple\.com\/app\/google-authenticator\/id388497605";/);
  assert.doesNotMatch(JS, /Microsoft/);
  assert.match(JS, /data-copy-account=/);
  assert.match(JS, /inputmode="numeric"[^>]+autocomplete="one-time-code"[^>]+maxlength="6"/);
  assert.doesNotMatch(JS, /<details class="acct-ayuda"><summary>' \+ esc\(T\("admin\.system\.account\.setup\.how_summary"/);
});

test("the Account controller owns verified setup state without an app-shell branch", () => {
  assert.match(JS, /function wantsSetup\(\)/);
  assert.match(JS, /setupState = \{ gen: mySetup, token: r\.json\.setup_token \}/);
  assert.doesNotMatch(APP, /location\.hash|SanaAdminRouter|hashchange|#app/);
});

test("direct Users links the self row to /admin/account", () => {
  assert.match(USERS, /function accountHref\(\) \{\s*return "\/admin\/account";/);
});
