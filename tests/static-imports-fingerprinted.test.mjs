// A served first-party module is reached at its fingerprinted URL
// (/static/platform/<name>.<hash8>.mjs, /static/modules/<module>/<name>.<hash8>.mjs,
// app/core/static_fingerprint.py), so a STATIC relative import inside it
// (`import { t } from "./i18n.mjs"`) resolves against that URL to the UNHASHED
// sibling: a second, uncached copy of the module that a rollout can swap under
// an old page, and the request behind salud's «error loading dynamically
// imported module: …/static/platform/i18n.mjs» on /admin/cola and
// /admin/my-patients (2026-11-18, admin-preferences.mjs). The patient
// wizard's service.mjs and upload-order.mjs did the same with
// `./wz-upload.mjs` (an import map papered over it) until the page's boot
// started importing wz-upload by its fingerprinted URL and handing it over in
// boot(opts.upload). A dependency is reached through window.SANA_STATIC
// (window.sanaImportStatic in the panel, the boot's importUrl on the patient
// site), handed over by the importer, or read from the data the page already
// carries; a relative dynamic import() stays allowed for the Node/Storybook
// branch that has no manifest. Scope: every .mjs/.js under static/ and app/
// (panel, patient site, every module's static files); vendor/ is third-party,
// served unhashed as a whole, so its relative imports stay consistent.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const SCANNED = ['static', 'app'];
// Matches across lines, so `import {\n  a,\n  b,\n} from "./x.mjs"` is caught
// too: the clause between the keyword and `from` holds no `;` nor `(`.
const RELATIVE_STATIC = /^[ \t]*(?:import|export)\b[^;()]*?\bfrom\s*["']\.{1,2}\/|^[ \t]*import\s*["']\.{1,2}\//m;

function walk(dir) {
  const out = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === 'node_modules' || entry.name === '__pycache__') continue;
    const path = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...walk(path));
    else if (/\.m?js$/.test(entry.name) && !/\.(test|stories)\.m?js$/.test(entry.name)) out.push(path);
  }
  return out;
}

test('the scan reaches the panel, the patient site and the module files', () => {
  const files = SCANNED.flatMap((dir) => walk(join(ROOT, dir))).map((path) => relative(ROOT, path));
  for (const expected of ['static/platform/i18n.mjs', 'static/root/admin-shell.js',
    'app/modules/turnos/service.mjs', 'app/modules/turnos/upload-order.mjs', 'app/modules/turnos/wz-upload.mjs']) {
    assert.ok(files.includes(expected), expected);
  }
});

test('no served module imports a sibling statically by a relative path', () => {
  const offenders = SCANNED.flatMap((dir) => walk(join(ROOT, dir)))
    .filter((path) => RELATIVE_STATIC.test(readFileSync(path, 'utf8')))
    .map((path) => relative(ROOT, path));
  assert.deepEqual(offenders, []);
});

test('the guard catches the forms it is about', () => {
  for (const source of ['import { t } from "./i18n.mjs";', "import * as F from '../platform/format.mjs';",
    'export { t } from "./i18n.mjs";', 'import "./side-effect.mjs";',
    'const a = 1;\nimport {\n  css as uploadCss,\n  zoneHtml,\n} from "./wz-upload.mjs";\n']) {
    assert.equal(RELATIVE_STATIC.test(source), true, source);
  }
  for (const source of ['  : import("./i18n.mjs");', '   import { render } from the fingerprinted module URL',
    'import { render } from "preact";', '// import { t } from "./i18n.mjs";',
    'import { a } from "/static/platform/a.mjs";\nvar b = "./b.mjs";']) {
    assert.equal(RELATIVE_STATIC.test(source), false, source);
  }
});
