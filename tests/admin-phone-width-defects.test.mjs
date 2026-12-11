import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const QUEUE_CSS = readFileSync(join(ROOT, 'static/platform/admin-queue.css'), 'utf8');
const DIRECT_CSS = readFileSync(join(ROOT, 'static', 'root', 'admin-direct.css'), 'utf8');
const SETTINGS_JS = readFileSync(join(ROOT, 'static/platform/admin-settings.mjs'), 'utf8');

// One left edge (UI review 2026-11-03): the section already sits on the panel gutter, so a
// stacked card adds no inset of its own — two stacked 16px paddings pushed the doctor cards
// and the day's rows 32px right of the search, the date and the «Médicos» label.
// 2026-11-08: the doctor cards gave way to one flat list; the doctor the list
// is narrowed to is named in a line on the same gutter as the search.
test('390px phone: the chosen doctor line starts on the page edge, no inset of its own', () => {
  assert.doesNotMatch(QUEUE_CSS, /queue-doctors-table/);
  assert.match(QUEUE_CSS, /\.queue-doctor-head\{display:flex;[^}]*margin:0 0 12px;\}/);
  assert.doesNotMatch(QUEUE_CSS, /\.queue-doctor-head\{[^}]*padding/);
  assert.match(DIRECT_CSS, /#sec-cola \.queue-controls,#sec-cola \.queue-doctor-head,#sec-cola>\.adm-empty,#cola-results>\.adm-empty\{padding-left:var\(--adm-gutter\);padding-right:var\(--adm-gutter\);\}/);
});

test('640px phone: the day\'s rows start on the page edge, no inset of their own', () => {
  assert.match(QUEUE_CSS, /@media\(max-width:640px\)/, 'has 640px media query');
  // 2026-11-28: no rule between patients — air separates them.
  assert.match(QUEUE_CSS, /\.queue-table tr\{border-bottom:0;padding:11px 0;\}/);
  assert.match(QUEUE_CSS, /\.queue-table td\{border-bottom:0;padding:2px 0;white-space:normal;\}/);
});

test('390px phone: users table converts to block layout without clipping Email column', () => {
  // 2026-11-30: Usuarios is a card of the panel's one phone card rule (tbl-cards):
  // the wrap stops clipping, the header goes and the cells wrap, for every table at once.
  const USERS_JS = readFileSync(join(ROOT, 'static/platform/admin-users.mjs'), 'utf8');
  assert.match(USERS_JS, /"cnt-table tbl-cards"/, 'users table opts into the shared card');
  assert.match(USERS_JS, /key: "usuario",[^\n]*card: "title"/, 'the user name is the card title');
  // The wrap is the list's size container: it stops clipping where it is named
  // tbl-card (window ≤760 before the engine runs, then the engine's switch).
  assert.match(DIRECT_CSS, /@media\(max-width:760px\)\{\.cnt-table-wrap:has\(>table\.tbl-cards\)\{container-name:tbl-card;overflow:visible;\}\}/);
  assert.match(DIRECT_CSS, /\.cnt-table-wrap\.tbl-as-cards:has\(>table\.tbl-cards\)\{container-name:tbl-card;overflow:visible;\}/);
  assert.match(DIRECT_CSS, /table\.cnt-table\.tbl-cards thead,table\.cnt-table\.tbl-cards colgroup\{display:none;\}/);
  assert.match(DIRECT_CSS, /table\.cnt-table\.tbl-cards td\[data-col\]\{[^}]*overflow-wrap:anywhere/);
  assert.doesNotMatch(DIRECT_CSS, /#sec-usuarios \.cnt-table thead\{display:none;\}/, 'no own stacking rule');
});

test('390px phone: settings asks for no Ctrl/Cmd+click', () => {
  // The pack chain is a list of checkboxes (one place per line), so there is
  // no keyboard instruction to hide on a phone and no native multi-select.
  assert.doesNotMatch(SETTINGS_JS, /set-chain-hint|<select multiple/,
    'the chain must not need a keyboard instruction');
  assert.match(SETTINGS_JS, /<div class="set-checks set-chain">/,
    'the chain is the panel checkbox list');
});
