/* copy-lint.test.mjs — the texts a patient or the desk reads follow the
   rules of tests/copy_rules.json (the product owner, 2026-12-01: «Abre hoy
   16 h», «Sin turnos, se habilitan el…» and the «·» between pieces came back
   screen by screen; a rule kept in a head is a rule nobody runs).

   ONE data file, ONE test:
   - every string of the es and en catalogs (locales/ and the modules' own);
   - every line both listing engines draw for the example pack (the demo's
     data): the server's site_listing_render.slot_html, through
     tests/copy_lint_server.py, and listing.mjs's own cell builders — and
     where the two say the same thing (the next walk-in window, the closed
     cell) they must say it with the same words;
   - tests/golden/copy_lines.json holds those lines, so a wording change is
     read in a diff and never slips in with a refactor.

   A new rule is one line in copy_rules.json (its `bad` and `good` examples
   are proven below). After a deliberate wording change:
     COPY_LINT_WRITE=1 node --test tests/copy-lint.test.mjs
   and read what moved. COPY_LINT_LIST=1 prints every catalog finding as
   «rule<TAB>key» (how an `allow` list is first built).

   Run:  node --test tests/copy-lint.test.mjs */
import test, { mock } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync, writeFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const root = new URL("../", import.meta.url);
const read = (rel) => JSON.parse(readFileSync(new URL(rel, root), "utf8"));
const DATA = read("tests/copy_rules.json");
const RULES = DATA.rules.map((r) => Object.assign({}, r, { re: new RegExp(r.pattern, "u" + (r.flags || "")) }));
const LANGS = ["es", "en"];
const GOLDEN = new URL("tests/golden/copy_lines.json", root);

// A Monday at 07:00 in the installation (America/Argentina/Buenos_Aires):
// the weekday signs are closed and open later today.
const NOW_LOCAL = "2026-11-23T07:00";
mock.timers.enable({ apis: ["Date"], now: Date.parse("2026-11-23T10:00:00Z") });
const L = await import("../static/platform/listing.mjs");
const Hours = await import("../static/platform/hours.mjs");

function findings(text, lang, where) {
  return RULES.filter((r) => r.on.includes(where) && (!r.langs || r.langs.includes(lang)) && r.re.test(text));
}

// ---- the rules themselves ---------------------------------------------------

test("every rule is well formed and proven on its own examples", () => {
  const ids = new Set();
  for (const r of RULES) {
    assert.ok(r.id && !ids.has(r.id), "rule id missing or repeated: " + r.id);
    ids.add(r.id);
    assert.ok(r.say && r.say.length > 10, r.id + ": `say` tells what to write instead");
    assert.ok(Array.isArray(r.on) && r.on.length && r.on.every((w) => w === "catalog" || w === "rendered"), r.id + ": on");
    assert.ok(r.re.test(r.bad), r.id + ": the pattern must match its `bad` example «" + r.bad + "»");
    assert.ok(!r.re.test(r.good), r.id + ": the pattern must not match its `good` example «" + r.good + "»");
    // what replaces a bad text breaks no other rule either
    for (const o of RULES) assert.ok(!o.re.test(r.good), r.id + ": its `good` example breaks " + o.id);
  }
});

test("the patient glossary: each term has a short meaning in es and en that passes the rules", () => {
  assert.ok(DATA.terms.length >= 3);
  for (const t of DATA.terms) {
    assert.ok(t.term && t.match && new RegExp(t.match, "iu").test(t.term), "term and its match: " + t.term);
    for (const lang of LANGS) {
      assert.ok(t[lang] && t[lang].length <= 80, t.term + ": a meaning of at most 80 characters in " + lang);
      assert.deepEqual(findings(t[lang], lang, "rendered").map((r) => r.id), [], t.term + " (" + lang + ")");
    }
  }
});

// ---- the catalogs -----------------------------------------------------------

function catalogDirs(lang) {
  const dirs = ["locales/" + lang + "/"];
  for (const mod of readdirSync(new URL("app/modules/", root)).sort()) {
    const rel = "app/modules/" + mod + "/locales/" + lang + "/";
    if (existsSync(new URL(rel, root))) dirs.push(rel);
  }
  return dirs;
}

function catalog(lang) {
  const out = [];
  for (const dir of catalogDirs(lang)) {
    for (const name of readdirSync(new URL(dir, root)).filter((n) => n.endsWith(".json") && !n.startsWith("_")).sort()) {
      for (const [key, value] of Object.entries(read(dir + name))) {
        if (!key.startsWith("_") && typeof value === "string") out.push({ file: dir + name, key, value });
      }
    }
  }
  return out;
}

// The catalog check itself: entries = {lang: [{file, key, value}]}.
function catalogCheck(entries) {
  const bad = [];
  const matched = new Map(RULES.map((r) => [r.id, new Set()]));
  let n = 0;
  for (const lang of Object.keys(entries)) {
    for (const s of entries[lang]) {
      n += 1;
      for (const r of findings(s.value, lang, "catalog")) {
        matched.get(r.id).add(s.key);
        if (!(r.allow || []).includes(s.key)) bad.push({ rule: r, s });
      }
    }
  }
  return { bad, matched, n };
}

// The drawn-lines check itself: got = {lang: {part: [row, ...]}}.
function renderedCheck(got) {
  const bad = [];
  let n = 0;
  for (const lang of Object.keys(got)) {
    for (const [part, list] of Object.entries(got[lang])) {
      for (const row of list) {
        for (const text of row.split(/ \| | => /)) {
          n += 1;
          for (const r of findings(text, lang, "rendered")) {
            bad.push({ rule: r, text: lang + " " + part + ": «" + text + "»\n    " + r.id + " — " + r.say });
          }
        }
      }
    }
  }
  return { bad, n };
}

test("a planted violation of each rule turns its check red (catalog key and drawn line)", () => {
  for (const r of RULES) {
    const lang = (r.langs || LANGS)[0];
    if (r.on.includes("catalog")) {
      const c = catalogCheck({ [lang]: [{ file: "planted.json", key: "planted.key", value: r.bad }] });
      assert.ok(c.bad.some((b) => b.rule.id === r.id), r.id + ": a catalog string «" + r.bad + "» must be reported");
    }
    if (r.on.includes("rendered")) {
      const d = renderedCheck({ [lang]: { rows: ["Cardiología | " + r.bad + " | Hospital"] } });
      assert.ok(d.bad.some((b) => b.rule.id === r.id), r.id + ": a drawn line «" + r.bad + "» must be reported");
    }
  }
});

test("the es and en catalogs follow every rule (or the key is in the rule's `allow`)", () => {
  const { bad, matched, n } = catalogCheck(Object.fromEntries(LANGS.map((lang) => [lang, catalog(lang)])));
  assert.ok(n > 4000, "the catalogs were read (" + n + " strings)");
  if (process.env.COPY_LINT_LIST) {
    for (const key of new Set(bad.map((b) => b.rule.id + "\t" + b.s.key))) console.log(key);
  }
  assert.equal(bad.length, 0, "\n" + bad.map((b) =>
    b.s.file + " " + b.s.key + ": «" + b.s.value + "»\n    " + b.rule.id + " — " + b.rule.say).join("\n"));
  // an allowed key that no longer breaks its rule leaves the list
  for (const r of RULES) {
    const stale = (r.allow || []).filter((k) => !matched.get(r.id).has(k));
    assert.deepEqual(stale, [], r.id + ": keys in `allow` that no longer match (remove them)");
  }
});

// ---- the lines both engines draw ---------------------------------------------

function lines(html) {
  return String(html)
    .replace(/<(script|style)\b[\s\S]*?<\/\1>/g, "\n")
    .replace(/<[^>]+>/g, "\n")
    .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;|&#34;/g, '"')
    .replace(/&#39;|&#x27;/g, "'").replace(/&nbsp;| /g, " ")
    .split("\n").map((s) => s.replace(/\s+/g, " ").trim()).filter(Boolean);
}

const COLS = [
  { key: "nombre", t: "link", href: "href" },
  { key: "centro", t: "text", sub: true },
  { key: "prox", t: "proximo" },
];
const CLOSED = [
  { estado: "fecha", dia: "2026-12-22", hora: "08:00" },
  { estado: "cerrado" },
];

function exampleRows() {
  const pack = read("packs/example-town/servicios.json");
  const raw = read("packs/example-town/centros-salud.json");
  const list = Array.isArray(raw) ? raw : raw.centros || raw.centers || Object.values(raw).find(Array.isArray) || [];
  const centers = new Map(list.map((c) => [c.slug || c.id, c.name || c.nombre]));
  const rows = [];
  let i = 0;
  for (const s of pack.servicios) {
    const centro = centers.get(s.centro) || "";
    const row = { nombre: s.nombre, href: "/service/" + s.id, centro, centro_href: "/center/" + s.centro };
    if (s.horario && s.modo !== "solicitud" && s.modo !== "solicitud_con_orden") {
      row.prox = { horario: s.horario, kind: "walkin" };
    } else {
      const k = i++ % 4;
      if (k === 0) row.prox = { dia: "2026-11-25", hora: "09:00", kind: "turno" };
      else if (k === 1) row.prox = { kind: "solicitud" };
      else row.prox = { kind: "solicitud", habilita: CLOSED[k - 2] };
    }
    rows.push(row);
  }
  return rows;
}

const ROWS = exampleRows();
const HORARIOS = [...new Set(ROWS.filter((r) => r.prox.horario).map((r) => r.prox.horario))].sort();
const CLOSED_ROWS = ROWS.filter((r) => r.prox.habilita).map((r) => ({ ap: r.prox.habilita, row: r }));

let SERVER = null;
function server() {
  if (SERVER) return SERVER;
  const run = spawnSync("python3", ["tests/copy_lint_server.py"], {
    cwd: fileURLToPath(root), encoding: "utf8", maxBuffer: 64 * 1024 * 1024,
    input: JSON.stringify({ now: NOW_LOCAL, langs: LANGS, cols: COLS, rows: ROWS, horarios: HORARIOS, closed: CLOSED_ROWS }),
  });
  assert.equal(run.status, 0, "the server engine did not render: " + run.stderr);
  SERVER = JSON.parse(run.stdout);
  return SERVER;
}

function clientWalkin(horario) {
  const e = Hours.estado(horario, undefined, []);
  if (!e || e.abierto || e.dia == null) return null;
  return L.walkinAbre(e, new Date(2026, 10, 23)).dow;
}

function rendered() {
  const out = {};
  for (const lang of LANGS) {
    const s = server()[lang];
    out[lang] = { rows: s.html.split(/<tr\b/).slice(1).map((tr) => lines("<tr" + tr).join(" | ")) };
  }
  // listing.mjs draws with the Spanish fallbacks when no catalog is inlined
  out.es.client_walkin = HORARIOS.map((h) => h + " => " + (clientWalkin(h) || ""));
  out.es.client_closed = CLOSED_ROWS.map((c) => lines(L.habilitaCell(c.ap, c.row)).join(" | "));
  return out;
}

test("the example pack gives the engines something to say", () => {
  assert.ok(ROWS.length > 50 && HORARIOS.length > 3 && CLOSED_ROWS.length > 5,
    ROWS.length + " rows, " + HORARIOS.length + " signs, " + CLOSED_ROWS.length + " closed");
});

test("both engines say the next walk-in window and the closed cell with the same words", () => {
  const s = server().es;
  for (const h of HORARIOS) assert.equal(clientWalkin(h), s.walkin[h], "«" + h + "»");
  CLOSED_ROWS.forEach((c, i) => {
    assert.deepEqual(lines(L.habilitaCell(c.ap, c.row)), lines(s.closed[i]), c.row.nombre);
  });
});

test("every line the two engines draw follows every rule", () => {
  const { bad, n } = renderedCheck(rendered());
  assert.ok(n > 300, "lines were drawn (" + n + ")");
  assert.deepEqual([...new Set(bad.map((b) => b.text))], []);
});

test("the drawn lines are the recorded ones (tests/golden/copy_lines.json)", () => {
  const got = { now: NOW_LOCAL, lines: rendered() };
  if (process.env.COPY_LINT_WRITE) {
    writeFileSync(GOLDEN, JSON.stringify(got, null, 1) + "\n");
    return;
  }
  const want = JSON.parse(readFileSync(GOLDEN, "utf8"));
  assert.deepEqual(got, want,
    "the wording of a listing changed: read the diff, then COPY_LINT_WRITE=1 node --test tests/copy-lint.test.mjs");
});
