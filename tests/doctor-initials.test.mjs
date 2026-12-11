/* A doctor without a photo looks the same on every patient surface (review
   2026-11-15, P37): one count of the two letters (format.py `initials`, held
   equal by listing.mjs and the appointment card) and one neutral circle
   (static/root/human-rounds.css; the listing's own sheet for .lst-av). */
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { card } from "./lineage/appointment-card.mjs";

const L = await import("../static/platform/listing.mjs");
const ROOT = new URL("..", import.meta.url).pathname;
const read = (rel) => readFileSync(new URL("../" + rel, import.meta.url), "utf8");

const NAMES = {
  "Dra. Lucía Martín": "LM",
  "Dr./Dra. Ana Pérez": "AP",
  "Lic. Juan Carlos de la Cruz": "JC",
  "María Florencia Etcheverry": "ME",
  "Klgo. Pablo Ruiz": "PR",
  "  Madonna ": "M",
  "dr. ÁLVARO ñandú": "ÁÑ",
  "Od. 2 Ernesto": "E",
  "Psic. Ana Pérez": "AP",
  "Bioq. Juan Ruiz": "JR",
  "Dra.": "",
  "": "",
};

test("the listing, the appointment card and the server count the same initials", () => {
  const cardInitials = card().initialsOf;
  const py = spawnSync("python3", ["-I", "-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(ROOT)})
from app.core import format
print(json.dumps({n: format.initials(n) for n in json.loads(sys.argv[1])}))
`, JSON.stringify(Object.keys(NAMES))], { encoding: "utf8" });
  assert.equal(py.status, 0, py.stderr);
  const server = JSON.parse(py.stdout);
  for (const [name, want] of Object.entries(NAMES)) {
    assert.equal(L.iniciales(name), want, "listing.mjs " + JSON.stringify(name));
    assert.equal(cardInitials(name), want, "appointment-card.mjs " + JSON.stringify(name));
    assert.equal(server[name], want, "format.py " + JSON.stringify(name));
  }
});

test("the three counts skip the same titles", () => {
  const list = (src) => JSON.parse("[" + src.match(/var (?:TITULOS|TITLES) = \[([^\]]*)\]/)[1] + "]").sort();
  const py = spawnSync("python3", ["-I", "-c", `
import json, sys
sys.path.insert(0, ${JSON.stringify(ROOT)})
from app.core import format
print(json.dumps(sorted(format._INITIALS_TITLES)))
`], { encoding: "utf8" });
  assert.equal(py.status, 0, py.stderr);
  const server = JSON.parse(py.stdout);
  assert.deepEqual(list(read("static/platform/listing.mjs")), server, "listing.mjs");
  assert.deepEqual(list(read("static/platform/appointment-card.mjs")), server, "appointment-card.mjs");
});

test("one neutral circle: the shared sheet paints it, no surface paints its own", () => {
  const shared = read("static/root/human-rounds.css");
  assert.match(shared, /:is\(\.mp-av:not\(\.mp-av--ph\), \.pf-av-i, \.pt-av-init\)\{background:var\(--av-ph,#eef0ee\);color:var\(--text\);\}/);
  assert.match(read("static/platform/listing.css"), /\.lst-av:not\(\.lst-av--ph\)\{background:var\(--av-ph,#eef0ee\);color:var\(--text\);\}/);
  // no colour slot left on the patient side
  assert.doesNotMatch(read("app/patient_web/site_shell.py"), /\.mp-av--[0-5]\{/);
  assert.doesNotMatch(read("app/patient_web/site_page_doctors.py"), /mp-av--\{/);
  assert.doesNotMatch(read("app/patient_web/site_listing_render.py"), /lst-av--\{/);
  assert.doesNotMatch(read("static/platform/listing.mjs"), /lst-av--' \+/);
  // the surfaces keep size and type only
  const own = [
    [read("app/patient_web/availability_pages.py"), /\.pf-av-i[^{}]*\{[^}]*\}/g],
    [read("static/platform/appointment-card.mjs"), /\.pt-av-init[^{}]*\{[^}]*\}/g],
  ];
  for (const [src, re] of own) {
    const rules = src.replace(/"\s*\+\s*"/g, "").match(re) || [];
    assert.ok(rules.length, "rule found: " + re);
    for (const rule of rules) assert.doesNotMatch(rule, /background|[;{]color:/, rule);
  }
});
