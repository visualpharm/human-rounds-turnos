// tests/week.test.mjs — grilla semanal (fusión de días iguales). Correr: node --test tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as I18n from "../static/platform/i18n.mjs";
import * as H from "../static/platform/hours.mjs";
import * as S from "../static/platform/week.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

function loadCatalog(lang) {
  const dir = join(ROOT, "locales", lang);
  const catalog = {};
  for (const fname of readdirSync(dir).filter((f) => f.endsWith(".json"))) {
    const rows = JSON.parse(readFileSync(join(dir, fname), "utf8"));
    for (const [k, v] of Object.entries(rows)) if (k !== "_comment") catalog[k] = v;
  }
  return catalog;
}

async function withLang(lang, run) {
  const catalog = loadCatalog(lang);
  I18n.setCatalog(catalog);
  const prevWindow = global.window;
  global.window = {
    document: {
      documentElement: { getAttribute: () => lang },
      readyState: "complete",
      querySelectorAll: () => [],
    },
  };
  try {
    run(S);
  } finally {
    I18n.setCatalog({});
    global.window = prevWindow;
  }
}

// Only the days with hours get a line (the product owner, 2026-11-16: «when he
// does not see patients, show nothing»): a closed day is simply not listed.

test("aperturas puntuales: martes y jueves, sin líneas de días cerrados", () => {
  const bs = S.bloques(H.parse("Martes 8 y 16 h; jueves 8 y 14 h"));
  assert.deepEqual(bs, [
    { label: "Martes", horas: ["08:00", "16:00"] },
    { label: "Jueves", horas: ["08:00", "14:00"] },
  ]);
});

test("intervalo L-V: una línea, el finde no aparece", () => {
  const bs = S.bloques(H.parse("Lunes a viernes de 8 a 13 h"));
  assert.deepEqual(bs, [{ label: "Lunes a viernes", horas: ["de 8 a 13"] }]);
});

test("un solo día con intervalo es una sola línea", () => {
  const bs = S.bloques(H.parse("Martes de 8 a 12 h"));
  assert.deepEqual(bs, [{ label: "Martes", horas: ["de 8 a 12"] }]);
});

test("días no seguidos con las mismas horas comparten la línea", () => {
  const bs = S.bloques(H.parse("Lunes, miércoles y viernes de 8 a 12 h; martes de 14 a 18 h"));
  assert.deepEqual(bs, [
    { label: "Lunes, miércoles y viernes", horas: ["de 8 a 12"] },
    { label: "Martes", horas: ["de 14 a 18"] },
  ]);
});

test("una única hora publicada se presenta como cita, no como apertura sin cierre", () => {
  const bs = S.bloques(H.parse("Lunes a viernes a las 6:15 h"));
  // the hour is bare and the block says it is one: the line is the catalog's
  // whole phrase `date.day_at` (tests/usability-round27-review-hours.test.mjs)
  assert.deepEqual(bs, [{ label: "Lunes a viernes", horas: ["06:15"], solo: true }]);
});

test("dos franjas el mismo día quedan ordenadas por hora", () => {
  const bs = S.bloques(H.parse("Martes de 16 a 20 y de 8 a 12 h"));
  assert.deepEqual(bs[0].horas, ["de 8 a 12", "de 16 a 20"]);
});

test("semana entera igual = un único bloque", () => {
  const bs = S.bloques(H.parse("Lunes a domingo de 8 a 20 h"));
  assert.deepEqual(bs, [{ label: "Lunes a domingo", horas: ["de 8 a 20"] }]);
});

test("week null/vacía: ninguna línea, render() no pinta nada", () => {
  assert.deepEqual(S.bloques(null), []);
  const host = {
    getAttribute: (name) => name === "data-horario" ? "Consultar" : "",
    ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
    innerHTML: "",
  };
  assert.equal(S.render(host, () => ({})), false);
  assert.equal(host.innerHTML, "");
});

test("shipped example schedules list each open day once and no closed day", () => {
  const { servicios } = JSON.parse(readFileSync(join(ROOT, "packs/example-town/servicios.json"), "utf8"));
  for (const s of servicios) {
    const wk = H.parse(s.horario);
    if (!wk) continue;
    const abiertos = [0, 1, 2, 3, 4, 5, 6].filter((d) => (wk[d] || []).length).length;
    const bs = S.bloques(wk);
    assert.ok(bs.every((b) => b.horas.length), s.horario);
    assert.ok(bs.length <= abiertos, s.horario);
  }
});

test("la tarjeta tiene tope de ancho, sin rejilla de dos columnas", () => {
  const src = readFileSync(new URL("../static/platform/week.mjs", import.meta.url), "utf8");
  assert.match(src, /\.sem-grid\{[^}]*max-width:30rem/);
  assert.doesNotMatch(src, /grid-template-columns|@container|No atiende|date\.closed/);
});

// ---- multi-idioma (the product owner, 2026-08-04): "Lunes a viernes" -> "Monday to
// Friday" — inglés capitaliza LOS DOS nombres (castellano baja el segundo a
// minúscula mid-frase), y "a las 06:15" -> "at 06:15" (tras la coma del día:
// minúscula, ronda 27).

test("bloques en inglés: los dos nombres capitalizados, con 'to'", async () => {
  await withLang("en", (S2) => {
    const bs = S2.bloques(H.parse("Lunes a viernes de 8 a 13 h"));
    assert.deepEqual(bs, [{ label: "Monday to Friday", horas: ["08:00–13:00"] }]);
  });
});

test("bloques en inglés: días sueltos con 'and', todos capitalizados", async () => {
  await withLang("en", (S2) => {
    const bs = S2.bloques(H.parse("Lunes y miércoles de 8 a 12 h"));
    assert.deepEqual(bs, [{ label: "Monday and Wednesday", horas: ["08:00–12:00"] }]);
  });
});

test("bloques en inglés: una única hora publicada dice 'at', no 'a las'", async () => {
  await withLang("en", (S2) => {
    const bs = S2.bloques(H.parse("Lunes a viernes a las 6:15 h"));
    assert.deepEqual(bs, [{ label: "Monday to Friday", horas: ["06:15"], solo: true }]);
    const host = {
      getAttribute: (name) => name === "data-horario" ? "Lunes a viernes a las 6:15 h" : "",
      ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
      innerHTML: "",
    };
    assert.equal(S2.render(host), true);
    assert.equal(host.innerHTML.replace(/<[^>]+>/g, ""), "Monday to Friday, at 06:15");
  });
});

test("castellano con el catálogo cargado: bloques() no se mueve", async () => {
  await withLang("es", (S2) => {
    const bs = S2.bloques(H.parse("Lunes a viernes de 8 a 13 h"));
    assert.deepEqual(bs, [{ label: "Lunes a viernes", horas: ["de 8 a 13"] }]);
  });
});

test("the native week renderer owns its real dependencies and exposes no compatibility global", () => {
  const src = readFileSync(new URL("../static/platform/week.mjs", import.meta.url), "utf8");
  assert.match(src, /importDep\("platform\/i18n\.mjs"/);
  assert.match(src, /importDep\("platform\/hours\.mjs"/);
  assert.match(src, /export \{ CSS, activeLang, bloques, init, render \}/);
  assert.doesNotMatch(src, /SanaWeek|module\.exports/);
});

test("render lists only the open day, in the active language, never «Closed»", async () => {
  await withLang("en", (Week) => {
    const host = {
      getAttribute: (name) => name === "data-horario" ? "Lunes de 8 a 12 h" : "",
      ownerDocument: { getElementById: () => ({}), createElement: () => ({}), head: { appendChild() {} } },
      innerHTML: "",
    };
    assert.equal(Week.render(host), true);
    assert.match(host.innerHTML, /Monday<\/span>, <span class="sem-h">08:00–12:00/);
    assert.doesNotMatch(host.innerHTML, /Closed|Tuesday/);
    assert.equal((host.innerHTML.match(/class="sem-b"/g) || []).length, 1);
  });
});
