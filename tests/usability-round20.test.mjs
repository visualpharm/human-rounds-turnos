// Agent usability study 2026-11-29, round 20. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as Search from "../static/platform/search.mjs";
import * as Cal from "../static/platform/calendar-grid.mjs";

const ROOT = path.dirname(path.dirname(fileURLToPath(import.meta.url)));

// c2: «hace 3 semanas me duele el codo derecho cuando agarro algo, no puedo
// levantar la pava ni tirar de la red y no me golpee» kept «red» alone (one
// hit, in Trabajo Social's «redes de cuidado») and listed only Trabajo Social.
test("what hurts pairs with where when the best word pairs with nothing", () => {
  const rows = [
    { nombre: "Traumatología", palabras: ["codo", "dolor de codo", "dolor al levantar el brazo"] },
    { nombre: "Trabajo Social", palabras: ["redes de cuidado", "derechos sociales"] },
    { nombre: "Ecodoppler", palabras: ["estudio vascular"] },
    { nombre: "Clínica médica", palabras: ["dolor", "duele"] },
    { nombre: "Odontología", palabras: ["dolor de muela", "me duele una muela"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const q = "hace 3 semanas me duele el codo derecho cuando agarro algo, no puedo levantar la pava ni tirar de la red y no me golpee";
  const q3 = Search.reducirQuery(q, contar, "es");
  assert.ok(q3, "a shorter query");
  const names = Search.buscar(rows, q3, campos, "es").map((r) => r.nombre);
  assert.ok(names.includes("Traumatología"), q3 + " -> " + names.join(", "));
  assert.ok(!names.includes("Trabajo Social"), q3 + " -> " + names.join(", "));
  // a sentence about the network of care still finds it
  const red = Search.reducirQuery("necesito ayuda con la red de cuidado de mi papa", contar, "es");
  assert.deepEqual(Search.buscar(rows, red || "", campos, "es").map((r) => r.nombre), ["Trabajo Social"]);
});

// Author's check: «me lesioné la rodilla … jugando al hockey» kept «lesione»
// (Cirugía plástica's «lesiones») and lost the knee.
test("how it happened never beats what hurts", () => {
  const rows = [
    { nombre: "Traumatología", palabras: ["rodilla", "dolor de rodilla", "esguince"] },
    { nombre: "Kinesiología", palabras: ["rehabilitación de rodilla"] },
    { nombre: "Cirugía plástica", palabras: ["lesiones de piel", "cicatrices"] },
    { nombre: "Dermatología", palabras: ["lesiones en la piel"] },
    { nombre: "Ecografía", palabras: ["ecografía de rodilla"] },
    { nombre: "Radiografía", palabras: ["placa de rodilla"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const q = Search.reducirQuery("me lesione la rodilla derecha jugando al hockey y no la puedo doblar", contar, "es");
  const names = Search.buscar(rows, q || "", campos, "es").map((r) => r.nombre);
  assert.ok(names.includes("Traumatología"), q + " -> " + names.join(", "));
  assert.ok(!names.includes("Cirugía plástica"), q + " -> " + names.join(", "));
});

// Round 21 author's check: «el médico me dijo que me vea un cirujano» kept
// «médico» (every general practitioner) and lost Cirugía.
test("the doctor who sent the patient never beats the one they ask for", () => {
  const rows = [
    { nombre: "Cirugía", palabras: ["cirujano", "hernia", "hernia inguinal"] },
    { nombre: "Traumatología", palabras: ["hernia de disco"] },
    { nombre: "Medicina general", palabras: ["médico de cabecera", "médico clínico"] },
    { nombre: "Medicina general - Anticoncepción", palabras: ["médico"] },
    { nombre: "Pediatría", palabras: ["médico de niños"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const q = Search.reducirQuery("tengo una hernia en la ingle y el medico me dijo que me vea un cirujano", contar, "es");
  const names = Search.buscar(rows, q || "", campos, "es").map((r) => r.nombre);
  assert.equal(names[0], "Cirugía", q + " -> " + names.join(", "));
  // a sentence with no other word still finds the doctors
  const solo = Search.reducirQuery("necesito un medico urgente por favor", contar, "es");
  assert.ok(!solo || Search.buscar(rows, solo, campos, "es").length, String(solo));
});

// Code review of round 20: «derecho del» is a side after a body part, a right
// after an article; and «médico» never narrows the word that names the service.
test("a side followed by «del» stays a side", () => {
  const rows = [
    { nombre: "Gastroenterología", palabras: ["dolor de abdomen", "dolor de panza"] },
    { nombre: "Derechos del paciente", palabras: ["derecho del paciente", "derecho a la salud"] },
    { nombre: "Medicina general", palabras: ["dolor"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const lado = Search.reducirQuery("me duele el costado derecho del abdomen desde ayer", contar, "es");
  const names = Search.buscar(rows, lado || "", campos, "es").map((r) => r.nombre);
  assert.ok(!names.includes("Derechos del paciente"), lado + " -> " + names.join(", "));
  const right = Search.reducirQuery("quiero saber cual es el derecho del paciente internado", contar, "es");
  assert.ok(Search.buscar(rows, right || "", campos, "es").map((r) => r.nombre).includes("Derechos del paciente"), String(right));
});

test("«médico» never pairs with the word that names the service", () => {
  const rows = [
    { nombre: "Cirugía", palabras: ["cirujano", "hernia"] },
    { nombre: "Medicina general", palabras: ["médico de cabecera"] },
    { nombre: "Cirugía médica", palabras: ["cirujano médico"] },
  ];
  const campos = (r) => ({ principal: [r.nombre], resto: r.palabras });
  const contar = (q) => {
    const hits = Search.buscarConPuntaje(rows, q, campos, "es");
    return { n: hits.length, tier: hits.length ? hits[0].score : null };
  };
  const q = Search.reducirQuery("busco un cirujano medico para operarme la vesicula pronto", contar, "es");
  assert.ok(!/medico/.test(q || ""), String(q));
});

// J8: the wizard's calendar started on the week of the first free day, three
// weeks out; it opens on this week so the patient sees how far off it is.
test("the wizard calendar opens on the current week", () => {
  const days = ["2026-12-16", "2026-12-17"].map((dia) => ({ dia, className: "medcal-libre" }));
  const html = Cal.gridHtml(days, { dateAttr: "data-slot-date", disableMissing: true, trimLeading: true, fromToday: true, today: "2026-11-29" });
  const shown = [...html.matchAll(/data-slot-date="(\d{4}-\d{2}-\d{2})"/g)].map((m) => m[1]);
  assert.equal(shown[0], "2026-11-23"); // 29 Nov 2026 is a Sunday: its week opens Monday 23
  assert.ok(html.includes('data-slot-date="2026-12-16"'));
  // a first free day already this week keeps the week it is in
  const near = Cal.gridHtml(days, { dateAttr: "data-slot-date", disableMissing: true, trimLeading: true, fromToday: true, today: "2026-12-17" });
  assert.equal([...near.matchAll(/data-slot-date="(\d{4}-\d{2}-\d{2})"/g)][0][1], "2026-12-14");
  // the wizard asks for it
  const src = fs.readFileSync(path.join(ROOT, "app/modules/turnos/service.mjs"), "utf8");
  assert.match(src, /trimLeading: true,\s*fromToday: true,/);
});

// J4: «Ver con cualquiera» ended the line and the other people's opening date
// ran on after it; that date is a paragraph of its own.
test("the other people's opening date is its own line", () => {
  const src = fs.readFileSync(path.join(ROOT, "app/modules/turnos/service.mjs"), "utf8");
  assert.match(src, /m\.siguiente\.despues \? '<p class="wz-calendar-next">' \+ esc\(m\.siguiente\.despues\) \+ "<\/p>"/);
});

// J3: a time only one person holds names that person in Confirmá instead of
// offering a choice the time does not allow.
test("Confirmá names the one person who holds the chosen time", () => {
  const src = ["service.mjs", "service-logic.mjs"].map((f) => fs.readFileSync(path.join(ROOT, "app/modules/turnos", f), "utf8")).join("\n");
  assert.match(src, /p\.horas\.indexOf\(clave\)/);
  assert.match(src, /service\.slots\.attended_by/);
  // the request carries that person and the receipt names them (code review)
  assert.match(src, /payload\.slot_medico_id = wiz\.slotUnico\.id/);
  assert.match(src, /\(unico && unico\.nombre\)/);
  const es = JSON.parse(fs.readFileSync(path.join(ROOT, "locales/es/service.json"), "utf8"));
  assert.equal(es["service.slots.attended_by"], "Te atiende {name}.");
});
