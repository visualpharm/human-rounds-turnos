// The type scale of the public site and the patient account (2026-11-29).
//
// Text there has four sizes, the tokens --fs-body / --fs-block / --fs-title /
// --fs-display of static/root/tokens.css. A font size written as a number in
// first-party source (a `font-size:` declaration, the size inside a `font:`
// shorthand, a `fontSize` in script, an SVG `font-size=""` attribute) is red:
// a fifth size starts with one literal.
//
// Three groups are not held to the tokens:
//   - STANDALONE: pages that do not load tokens.css. Literals stay, but only the
//     values of the scale.
//   - NOT_SCREEN: paper and mail, measured in their own units.
//   - the staff panel: its own scale comes later; until then the number of
//     literals per file may only go down (tests/type-scale-floor.json).
//
// After removing literals from a panel file, lower its floor:
//   TYPE_SCALE_WRITE=1 node --test tests/type-scale.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { join } from "node:path";

const ROOT = new URL("..", import.meta.url).pathname;
const FLOOR = join(ROOT, "tests", "type-scale-floor.json");
const TOKENS = ["--fs-body", "--fs-block", "--fs-title", "--fs-display"];
const SCALE_PX = new Set([16, 20, 24, 28, 36]); // 24 and 28 are the phone values of title and display

const STANDALONE = new Set([
  "app/auth/password_reset.py", "app/cuentas/test_portal.py", "app/ops/setup.py",
  "app/ops/demo_installation.py", "templates/auth-sso.html", "templates/auth-test.html",
  "templates/auth-renaper-error.html",
]);
const NOT_SCREEN = new Set([
  "app/modules/intake/door_poster.html", "app/modules/intake/print_base.html",
  "app/modules/intake/print_not_found.html", "app/modules/intake/print_orden.html",
  "app/modules/intake/print_receta.html", "app/modules/intake/printable.py",
  "app/modules/intake/intake_admin.py", "app/notifications/send.py",
]);
const SKIP_PREFIX = ["static/fonts/", "static/vendor/"];

function isPanel(path) {
  const name = path.slice(path.lastIndexOf("/") + 1);
  return /^(admin|doctor-workspace|hsi-sync)/.test(name) || path.includes("admin_panel") ||
    path.startsWith("templates/admin/") || path === "templates/forbidden-screen.html";
}

function sources() {
  const r = spawnSync("git", ["ls-files", "--cached", "--others", "--exclude-standard", "static", "app", "packs", "templates"],
    { cwd: ROOT, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
  assert.equal(r.status, 0, r.stderr);
  const files = r.stdout.split("\n").filter((f) => /\.(css|mjs|js|py|html)$/.test(f) &&
    !SKIP_PREFIX.some((p) => f.startsWith(p)));
  assert.ok(files.length > 200, "the scan found " + files.length + " files: it is reading the wrong place");
  return files;
}

// A size value that is not a number: a token, the nav's own size, or inheritance.
const ALLOWED = /^(var\(--fs-(body|block|title|display)\)|var\(--nav-size(?:,16px)?\)|var\(--section-h-size\)|inherit|0|100%|1em)$/;

// Every literal font size of a text: [{line, text, px}] (px is null for a non-px literal).
export function literals(text) {
  const out = [];
  const add = (m, value) => {
    const v = value.replace(/\s*!important/, "").trim();
    if (ALLOWED.test(v)) return;
    const px = /^([\d.]+)px$/.exec(v);
    out.push({ line: text.slice(0, m.index).split("\n").length, text: m[0].slice(0, 80), px: px ? Number(px[1]) : null });
  };
  let m;
  const decl = /font-size\s*:\s*([^;"'}<\\]+)/g;
  while ((m = decl.exec(text))) add(m, m[1]);
  // `font: 600 15px/1.2 var(--font)`: the size is the first length after the weight/style words.
  const short = /(?<![-\w])font\s*:\s*(?:(?:var\([^)]*\)|[\w.]+)\s+){0,3}?([\d.]+(?:px|rem|em|%))(?=[/\s])/g;
  while ((m = short.exec(text))) add(m, m[1]);
  const js = /fontSize\s*[:=]\s*["'`]?([^;"'`,}\n]+)/g;
  while ((m = js.exec(text))) add(m, m[1]);
  const svg = /font-size=\\?["']([^"'\\]+)/g;
  while ((m = svg.exec(text))) add(m, /^[\d.]+$/.test(m[1]) ? m[1] + "px" : m[1]);
  return out;
}

test("the scale is four tokens, defined once", () => {
  const css = readFileSync(join(ROOT, "static/root/tokens.css"), "utf8");
  const defined = new Set([...css.matchAll(/(--fs-[\w-]+)\s*:/g)].map((m) => m[1]));
  assert.deepEqual([...defined].sort(), [...TOKENS].sort(), "a new --fs-* token is a fifth size: reuse one of the four");
  for (const m of css.matchAll(/--fs-[\w-]+\s*:\s*([^;]+);/g)) {
    const px = /^([\d.]+)px$/.exec(m[1].trim());
    assert.ok(px && Number(px[1]) >= 16, "a scale token under 16px is small print: " + m[0]);
  }
});

test("the detector sees every way of writing a size", () => {
  const n = (s) => literals(s).length;
  assert.equal(n(".a{font-size:15px}"), 1);
  assert.equal(n(".a{font-size: 0.9rem !important;}"), 1);
  assert.equal(n(".a{font-size:clamp(20px,4vw,28px)}"), 1);
  assert.equal(n(".a{font:600 15px/1.2 var(--font)}"), 1);
  assert.equal(n("el.style.fontSize = '14px';"), 1);
  assert.equal(n('<text font-size="11">'), 1);
  assert.equal(n(".a{font-size:var(--fs-body)}.b{font:600 var(--fs-block)/1.2 var(--font)}"), 0);
  assert.equal(n(".a{font-size:var(--nav-size,16px)}.b{font-size:inherit}.c{font-size:0}"), 0);
  assert.equal(n(".a{font-size:var(--nav-size,13px)}"), 1);
  assert.equal(n(".a{font:var(--nav-weight,400) 13px var(--font)}"), 1);
  assert.equal(n(".a{font-size:var(--my-own-size)}"), 1);
});

test("the public site and the patient account take every font size from the scale", () => {
  const found = [];
  for (const f of sources()) {
    if (isPanel(f) || NOT_SCREEN.has(f) || f === "static/root/tokens.css") continue;
    const lits = literals(readFileSync(join(ROOT, f), "utf8"));
    for (const l of lits) {
      if (STANDALONE.has(f) && l.px !== null && SCALE_PX.has(l.px)) continue;
      found.push(f + ":" + l.line + " — " + l.text);
    }
  }
  assert.equal(found.length, 0,
    found.length + " font sizes outside the scale. Use var(--fs-body), var(--fs-block), var(--fs-title) or " +
    "var(--fs-display) (static/root/tokens.css); a page without tokens.css writes 16, 20, 28 or 36px:\n" + found.join("\n"));
});

test("the staff panel does not gain literal font sizes", () => {
  const now = {};
  for (const f of sources()) {
    if (!isPanel(f)) continue;
    const n = literals(readFileSync(join(ROOT, f), "utf8")).length;
    if (n) now[f] = n;
  }
  if (process.env.TYPE_SCALE_WRITE === "1") {
    writeFileSync(FLOOR, JSON.stringify(now, null, 2) + "\n");
    return;
  }
  const floor = JSON.parse(readFileSync(FLOOR, "utf8"));
  const grown = Object.keys(now).filter((f) => now[f] > (floor[f] || 0))
    .map((f) => f + ": " + now[f] + " literal font sizes, the floor is " + (floor[f] || 0));
  assert.equal(grown.length, 0,
    "the panel's literal font sizes only go down (reuse a size the file already has through a shared class):\n" + grown.join("\n"));
});
