/* listing-walkin-group.test.mjs — a walk-in row tells today's opening AND
   closing and links to the whole week; «sin turno, por llegada» is said once,
   beside the group's title, when every row of the group is walk-in (the
   product owner, 2026-11-24). Twin: tests/test_walkin_group_note.py.

   Run:  node --test tests/listing-walkin-group.test.mjs */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const L = await import("../static/platform/listing.mjs");
const H = await import("../static/platform/hours.mjs");
const SRC = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");

test("estado gives the closing of the next opening", () => {
  const e = (H.default || H).estado("Lunes a viernes de 8 a 13 h", new Date(2026, 10, 23, 7, 0), []);
  assert.equal(e.min, 8 * 60);
  assert.equal(e.fin, 13 * 60);
});

test("the walk-in phrase is the window, never «Abre …» (the product owner, 2026-12-01)", () => {
  assert.equal(L.walkinWindow("Hoy", "18:00", "21:00"), "Hoy de 18 a 21");
  assert.equal(L.walkinWindow("Mañana", "08:00", "12:30"), "Mañana de 8 a 12:30");
  // a sign with no closing hour, and one with no hour at all
  assert.equal(L.walkinWindow("Hoy", "16:00", ""), "Hoy desde las 16");
  assert.equal(L.walkinWindow("Vie 4 dic", "", ""), "Vie 4 dic");
  assert.match(SRC, /var dow = walkinWindow\(dia, hora, hora && e\.fin != null \? Hours\.hora\(e\.fin\) : ""\)/);
  assert.doesNotMatch(SRC, /listing\.walkin\.opens|listing\.walkin\.range|"Abre /);
});

test("a group whose rows are all walk-in", () => {
  const pcol = { key: "prox", t: "proximo" };
  const rows = [
    { grupo: { id: "de" }, prox: { kind: "walkin", horario: "x" } },
    { grupo: { id: "de" }, prox: { abre: { dow: "Hoy de 18 a 21" } } },
    { grupo: { id: "mx" }, prox: { open: true } },
    { grupo: { id: "mx" }, prox: { dia: "2026-11-25", hora: "09:00" } },
  ];
  assert.deepEqual(L.gruposWalkin(rows, pcol), { de: true, mx: false });
  assert.deepEqual(L.gruposWalkin(rows, null), {});
});

test("the group's title takes the note once; an existing secondary stays", () => {
  const g = L.grupoConNota({ id: "de", primary: "Demanda espontánea" }, true);
  assert.equal(L.grupoRow(g, 2),
    '<tr class="lst-grp"><th colspan="2"><span class="lst-grp-d">Demanda espontánea</span>' +
    '<span class="lst-grp-l"> sin turno, por llegada</span></th></tr>');
  const own = { id: "x", primary: "P", secondary: "Laboratorio" };
  assert.equal(L.grupoConNota(own, true), own);
  assert.equal(L.grupoConNota({ id: "y" }, false).secondary, undefined);
});

test("an admission-desk row is not walk-in", () => {
  const pcol = { key: "prox", t: "proximo" };
  const rows = [{ grupo: { id: "a" }, prox: { kind: "walkin", admision: { centro: "CAPS" } } }];
  assert.deepEqual(L.gruposWalkin(rows, pcol), { a: false });
});

test("a group with its own secondary keeps the note on each row", () => {
  assert.match(SRC, /notaEnGrupo = !!\(r\.grupo && walkinG\[r\.grupo\.id\] && !r\.grupo\.secondary\)/);
});

test("the specialty column folds by specialty, not by the service link", () => {
  assert.match(SRC, /href: "esp_href", same: "esp_otros_href"/);
  assert.match(SRC, /String\(r\[c\.same \|\| ""\] \|\| r\[c\.href \|\| ""\]/);
});

test("«Otros médicos de la especialidad» prefers the specialty page", () => {
  assert.match(SRC, /"esp_otros_href" in row \? row\.esp_otros_href : row\.esp_href/);
});

test("«Horarios» goes to the week on the row's page, only when there are hours", () => {
  assert.equal(L.horasLink({ horario: "Lunes de 8 a 13 h" }, "/service/x"),
    ' <a class="stz-link lst-hours" href="/service/x#horarios">Horarios</a>');
  assert.equal(L.horasLink({ horario: "x" }, "/service/x#top"),
    ' <a class="stz-link lst-hours" href="/service/x#top">Horarios</a>');
  assert.equal(L.horasLink({ kind: "walkin" }, "/service/x"), "");
  assert.equal(L.horasLink({ horario: "x" }, ""), "");
});
