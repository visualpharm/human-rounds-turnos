/* usability-round56-listing.test.mjs — usability round 56, J8, the home's results table.

   In a walk-in row («Puericultura», CAPS Pinamar, c2) the centre name opened
   the service page again — the page the row's name already opens — so the
   mother could not reach the centre page, with its hours and its WhatsApp,
   from the list. Rule: in a row with no booking (walk-in, with or without
   an order) the centre opens the centre's own page. A row that books keeps
   round 41's rule (J6): its centre opens that service at that centre.

   Run:  node --test tests/usability-round56-listing.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as S from "../static/platform/search.mjs";
import * as L from "../static/platform/listing.mjs";

globalThis.document = globalThis.document || { documentElement: { lang: "es" } };

const CENT = {
  "caps-pinamar": { slug: "caps-pinamar", name: "CAPS Pinamar" },
  "hospital": { slug: "hospital", name: "Hospital" },
  "oncologia": { slug: "oncologia", name: "Oncología", host: "hospital", sub_name: "Oncología" },
};
const centroDe = (cols) => L.expandCols(cols).find((c) => c.key === "centro");
const href = (s) => S.servRow(s, CENT)[centroDe(S.servCols()).href];

test("J8: the centre of a walk-in row opens the centre's page", () => {
  assert.equal(href({ id: "puericultura", nombre: "Puericultura", centro: "caps-pinamar", modo: "walkin" }), "/center/caps-pinamar");
  assert.equal(href({ id: "lab", nombre: "Laboratorio", centro: "caps-pinamar", modo: "walkin_con_orden" }), "/center/caps-pinamar");
});

test("J8: a walk-in in a unit of a host opens the place the cell names", () => {
  assert.equal(href({ id: "quimio", nombre: "Quimioterapia", centro: "oncologia", modo: "walkin" }), "/center/hospital");
});

test("J8: a row that books keeps round 41's rule", () => {
  assert.equal(href({ id: "trauma", nombre: "Traumatología", centro: "caps-pinamar", modo: "solicitud" }), "/service/trauma");
  assert.equal(href({ id: "eco", nombre: "Ecografía", centro: "caps-pinamar", modo: "solicitud_con_orden" }), "/service/eco");
});

/* J1 (major): a walk-in with no hours anywhere (not its own, not its
   centre's) said only «Vení en el día». The server's cell now carries
   `pregunta` + `pregunta_href` (site_availability._walkin_cell) and both
   table engines print it under the cell as a link to the centre's WhatsApp
   or phone: whenOrAsk here, site_listing_render.when_or_ask on the server. */
const SIN_HORAS = {
  v: "Vení en el día", kind: "walkin",
  pregunta: "Preguntá el horario por WhatsApp +54 2254 60-2222", pregunta_href: "https://wa.me/5492254602222",
};

test("J1: a walk-in cell with no hours says whom to ask, as a link", () => {
  assert.equal(typeof L.whenOrAsk, "function");
  const html = L.whenOrAsk(SIN_HORAS);
  assert.match(html, /class="lst-when lst-when--muted">Vení en el día<\/span>/);
  assert.match(html, /<span class="lst-time-note"><a href="https:\/\/wa\.me\/5492254602222">Preguntá el horario por WhatsApp \+54 2254 60-2222<\/a><\/span>/);
});

test("J1: a cell without the ask line is the plain one, as before", () => {
  assert.equal(L.whenOrAsk({ v: "Vení en el día", kind: "walkin" }),
    '<span class="lst-when lst-when--muted">Vení en el día</span>');
});

test("J1: the estado and próximo cells both end in whenOrAsk", () => {
  const src = readFileSync(new URL("../static/platform/listing.mjs", import.meta.url), "utf8");
  assert.equal(src.split("return whenOrAsk(p);").length - 1, 2);
});
