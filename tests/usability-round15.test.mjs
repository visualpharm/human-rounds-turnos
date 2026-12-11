// Agent usability study 2026-11-29, round 15. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as B from "../static/platform/search.mjs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");

// J1: «…me falta el aire al subir la escalera» shortened to «subir», which
// only finds the platform's hidden «Subí tu orden» page: a blank home.
test("the home's sentence reducer never settles on the order-upload page", () => {
  const home = read("templates/index.html");
  assert.match(home, /if \(c\[0\] === ENLACES && top\.row && top\.row\.id === "subir-orden"\) persona = true;/);
});

// J2: the account card said «Pediste: Cualquier horario», the receipt «Esta semana».
test("a no-slots request keeps the timing the person tapped in the chat", () => {
  const service = read("app/modules/turnos/service.mjs");
  const src = service.match(/var PLAZO_RE = (\/.*\/i);/);
  assert.ok(src, "PLAZO_RE");
  const re = new Function("return " + src[1])();
  const fold = (s) => s.normalize("NFD").replace(/[̀-ͯ]/g, "");
  for (const s of ["Esta semana", "Mañana", "Cuanto antes", "Urgente", "Ya mismo", "Puede esperar", "This week"]) {
    assert.ok(re.test(fold(s)), s);
  }
  for (const s of ["Me duele mucho esta semana", "Tos", "No sé"]) assert.ok(!re.test(fold(s)), s);
  assert.match(service, /wiz\.preferencia = T\("service\.time\.any_time", null, "Cualquier horario"\) \+ \(plazo \? " · " \+ plazo : ""\);/);
});

// J6: «Se habilitan a partir de: Martes 1, 08:00» left the month out.
test("the no-slots opening date says its month", () => {
  const service = read("app/modules/turnos/service.mjs");
  assert.match(service, /var cuando = \(Dates && Dates\.larga && Dates\.larga\(ap\.dia, ap\.hora\)\) \|\| ap\.dia;/);
  assert.match(service, /cuando = relDia \+ ", " \+/);
});

// Review of round 15: a tapped «Mañana» after « · » is a date, not the morning band.
test("the desk reads the band only from the preference's first segment", () => {
  const admin = read("static/root/admin-app.js");
  assert.match(admin, /function prefGeneral\(p\)\{[\s\S]{0,300}split\(' · '\)\[0\]/);
  assert.match(admin, /const p=\(s\.preferencia_horario\|\|''\)\.split\(' · '\)\[0\]\.toLowerCase\(\);/);
  const queue = read("app/modules/turnos/booking_queue.py");
  assert.match(queue, /split\(" · "\)\[0\]\)/);
});

// J7: «psicóloga para mi hija de 9 años» listed Psicología adultos first.
test("a sentence about a child lists the children's service first", () => {
  const rows = [{ nombre: "Psicología adultos" }, { nombre: "Psicología" }, { nombre: "Psicología infantil" }];
  const name = (r) => r.nombre;
  assert.deepEqual(B.porEdad(rows, "psicóloga para mi hija de 9 años", name, "es").map(name),
    ["Psicología infantil", "Psicología", "Psicología adultos"]);
  assert.deepEqual(B.porEdad(rows, "psicóloga para mi nene", name, "es").map(name)[0], "Psicología infantil");
  assert.deepEqual(B.porEdad(rows, "mi bebé de 8 meses", name, "es").map(name)[0], "Psicología infantil");
  // an adult child, or no child at all, keeps the order
  assert.equal(B.porEdad(rows, "psicóloga para mi hijo de 30 años", name, "es"), rows);
  assert.equal(B.porEdad(rows, "psicóloga para mí", name, "es"), rows);
  // a duration is not an age
  assert.equal(B.porEdad(rows, "me duele la rodilla hace 3 meses", name, "es"), rows);
  assert.equal(B.porEdad(rows, "tos desde hace 2 años", name, "es"), rows);
  // English reads its own words of a child since usability round 27 (J13)
  assert.equal(B.porEdad(rows, "psychologist for my daughter", name, "en").map(name)[0], "Psicología infantil");
  assert.equal(B.porEdad(rows, "psychologist for me", name, "en"), rows);
  const home = read("templates/index.html");
  // round 42 F1: the home hands porEdad the rows the words found
  assert.match(home, /if \(Search\.porEdad\) svs = Search\.porEdad\(svs, q, function \(s\) \{ return s\.nombre; \}, null, hallados\);/);
});
