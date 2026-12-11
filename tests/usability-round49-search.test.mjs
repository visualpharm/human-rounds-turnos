/* usability-round49-search.test.mjs — usability round 49, J5 (pinamar).

   «certificado de discapacidad» on the home search found Trabajo Social
   alone: the national CUD guide (/certificado-unico-de-discapacidad) is not a
   search row anywhere, and a centre is found by its name and address only.
   The guide becomes a row the way every other informational page is one: an
   entry of the pack's enlaces.json. That entry is DATA (the pinamar pack's
   owner adds it); this test is its contract through the real matcher — the
   home page's search, step by step (tests/fixtures/round29-home.mjs) — over
   rows shaped as the pinamar pack's.

   The entry names NO `centro`: an enlaces entry with `centro` becomes that
   centre's one page (site_centers._center_pages), and /center/<slug> would
   answer 301 to the guide. The guide itself lists the office under «Dónde
   hacerlo en <ciudad>» (info_pages._local_centers_html, round 49 J4).

   Run:  node --test tests/usability-round49-search.test.mjs   (from the root) */
import test from "node:test";
import assert from "node:assert/strict";
import { inicio } from "./fixtures/round29-home.mjs";

const SERV = [
  { id: "trabajo-social", nombre: "Trabajo Social", centro: "caps-a", categoria: "consultorios",
    palabras: ["asistente social", "certificado de discapacidad", "cud", "pensión", "subsidio", "trabajo social"] },
  { id: "terapia-ocupacional", nombre: "Terapia Ocupacional", centro: "caps-a", categoria: "especialidades",
    palabras: ["discapacidad", "rehabilitación", "terapia ocupacional"] },
  { id: "medicina-general", nombre: "Medicina general", centro: "caps-a", categoria: "consultorios",
    palabras: ["apto físico", "certificado", "certificado de salud", "médico", "receta"] },
];
const CENT = [
  { slug: "caps-a", name: "CAPS Norte", address: "Calle 1 100" },
  { slug: "discapacidad", name: "Coordinación de Discapacidad y Centro de Día", address: "Av. del Parque y España" },
];
const HOY = [];
// the entry the data note asks for, as the page's enlaceRow reads it
const GUIA = { enlace: true, id: "cud", nombre: "Certificado único de discapacidad (CUD)",
  href: "/certificado-unico-de-discapacidad", slug_centro: "",
  palabras: ["CUD", "certificado de discapacidad", "certificado único de discapacidad", "renovar el CUD"] };
const GUIA_FILA = "lnk:" + GUIA.nombre;
const OFICINA = "lnk:Coordinación de Discapacidad y Centro de Día";
const cat = (links) => ({ lang: "es", SERV, LINKS: links, CENT });

test("J5: without the entry the guide is no row (the defect, today's pack)", () => {
  const r = inicio(cat(HOY), "certificado de discapacidad");
  assert.deepEqual([...r], ["svc:trabajo-social"]);
});

test("J5: with the entry the guide leads every way of asking for the CUD", () => {
  for (const q of ["certificado de discapacidad", "cud", "certificado único de discapacidad", "renovar el cud"]) {
    const r = inicio(cat([GUIA]), q);
    assert.equal(r[0], GUIA_FILA, q);
  }
  // the service that also does the paperwork stays under it
  assert.deepEqual([...inicio(cat([GUIA]), "certificado de discapacidad")], [GUIA_FILA, "svc:trabajo-social"]);
});

test("J5: «discapacidad» shows the guide, then the office, then the services", () => {
  const r = [...inicio(cat([GUIA]), "discapacidad")];
  assert.deepEqual(r.slice(0, 2), [GUIA_FILA, OFICINA]);
  assert.ok(r.includes("svc:terapia-ocupacional") && r.includes("svc:trabajo-social"));
});

test("J5: «certificado» alone still lists the doctor's certificate", () => {
  const r = [...inicio(cat([GUIA]), "certificado")];
  assert.ok(r.includes("svc:medicina-general"), r.join(" | "));
});
