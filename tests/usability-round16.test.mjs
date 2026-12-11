// Agent usability study 2026-11-29, round 16. Each fix is pinned here by what
// the patient reads, running the module's own code where it can run alone.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const read = (p) => readFileSync(new URL("../" + p, import.meta.url), "utf8");

// J3: «lo necesito esta semana» typed in the case chat; the card said
// «Pediste: Cualquier horario».
test("a timing typed in a sentence reaches the request like a tapped one", () => {
  const service = read("app/modules/turnos/service.mjs");
  const re = service.match(/var PLAZO_LIBRE_RE = (\/.*\/g);/);
  const et = service.match(/var PLAZO_ETIQUETA = (\{[\s\S]*?\});/);
  assert.ok(re && et, "PLAZO_LIBRE_RE / PLAZO_ETIQUETA");
  const RE = new Function("return " + re[1])();
  const ETIQUETA = new Function("return " + et[1])();
  const plazo = (txt) => {
    let out = null, hit;
    const t = txt.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
    RE.lastIndex = 0;
    while ((hit = RE.exec(t))) out = ETIQUETA[hit[1]] || out;
    return out;
  };
  assert.equal(plazo("Me duele la muela, lo necesito esta semana"), "Esta semana");
  assert.equal(plazo("Lo antes posible por favor"), "Cuanto antes");
  assert.equal(plazo("No es urgente, puede ser el próximo mes"), "El próximo mes");
  assert.equal(plazo("no es urgente"), "Puede esperar");
  // «hoy» in a sentence is when the pain started, not a deadline
  assert.equal(plazo("Hoy me empezó a doler"), null);
  assert.equal(plazo("Tos y fiebre"), null);
  assert.match(service, /if \(out\) return out;/);
});

// J8: «La preparación depende de qué parte del cuerpo…» twice in one block
// (summary and fasting note), and no fasting hours for an adult.
test("a preparation's fasting note never restates its summary", () => {
  const fold = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  for (const pack of ["packs/global/estudios-preparacion.json", "packs/example-town/estudios-preparacion.json"]) {
    const data = JSON.parse(read(pack));
    const estudios = data.estudios || [];
    assert.ok(estudios.length > 0, pack);
    for (const e of estudios) {
      const nota = fold(e.ayuno && e.ayuno.nota), res = fold(e.resumen);
      if (!nota.length || !res.length) continue;
      const share = res.slice(0, 5).filter((w) => nota.slice(0, 8).includes(w)).length;
      assert.ok(share < 4, `${pack} ${e.id}: «${e.ayuno.nota}» restates «${e.resumen}»`);
    }
    const eco = estudios.find((e) => e.id === "ecografia-general");
    assert.match(eco.ayuno.nota, /^Abdominal: 8 horas de ayuno/);
  }
});

// J6: the check timed out waiting for a tick and the page said «Volvé a subir
// la orden»; the person had to choose the file again.
test("a check that waits for a tick keeps the file and says to tick the box", () => {
  const up = read("app/modules/turnos/upload-order.mjs");
  assert.match(up, /Marcá la casilla de verificación y tocá Subir la orden\./);
  assert.match(up, /if \(uploadStepIsCurrent\(\)\) pedirCasilla\(currentFile, onFileWhenReady\);/);
  assert.match(up, /if \(enviarArchivo\) pedirCasilla\(file, enviarArchivo\);/);
  const es = JSON.parse(read("locales/es/upload.json"));
  assert.equal(es["upload.action.send_order"], "Subir la orden");
  // the tick wording names the button it points to
  assert.ok(es["upload.error.turnstile_tick"].includes(es["upload.action.send_order"]));
});
