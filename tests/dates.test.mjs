// tests/dates.test.mjs — formato amigable de fechas (Sana Turnos). Correr: node --test tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import * as I18n from "../static/platform/i18n.mjs";
const F = await import("../static/platform/dates.mjs");

// "Ahora" fijo: viernes 2026-07-10, 11:00 (verificado: 10/07/2026 es viernes).
// Instante en ART (UTC-3, el huso de la instalación): "hoy" no depende del huso de quien corre el test.
const NOW = new Date("2026-07-10T11:00:00-03:00");

// Sin `window` (arriba), T() siempre cae al fallback castellano — lo que
// prueba que el castellano no se movió. Para probar el INGLÉS de verdad hay
// Multi-idioma: catálogo real via setCatalog on the shared canonical module.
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

function withLang(lang, run) {
  const catalog = loadCatalog(lang);
  const prevWindow = global.window;
  I18n.setCatalog(catalog);
  global.window = {
    document: { documentElement: { getAttribute: () => lang } },
  };
  try {
    run(F);
  } finally {
    I18n.setCatalog({});
    global.window = prevWindow;
  }
}

test("hoy", () => {
  assert.equal(F.amigable("2026-07-10", "14:40", NOW), "Hoy, 14:40");
});

test("mañana", () => {
  assert.equal(F.amigable("2026-07-11", "09:00", NOW), "Mañana, sábado 11, 09:00");
  // la palabra sola sigue para quien la compara o la recorta
  assert.equal(F.dia("2026-07-11", NOW), "Mañana");
  assert.equal(F.diaFechado("2026-07-11", NOW), "Mañana, sábado 11");
  assert.equal(F.diaFechado("2026-07-10", NOW), "Hoy");
  assert.equal(F.diaFechado("2026-07-14", NOW), "Martes 14 de julio");
});

test("mañana cruza fin de mes", () => {
  const now = new Date("2026-07-31T20:00:00-03:00");
  assert.equal(F.amigable("2026-08-01", "08:15", now), "Mañana, sábado 1, 08:15");
});

test("resto de la semana: día + fecha completa", () => {
  // martes 14 de julio de 2026
  assert.equal(F.amigable("2026-07-14", "14:40", NOW), "Martes 14 de julio, 14:40");
});

test("sin hora: sólo la fecha", () => {
  assert.equal(F.amigable("2026-07-14", "", NOW), "Martes 14 de julio");
  assert.equal(F.amigable("2026-07-14", null, NOW), "Martes 14 de julio");
});

test("otro año agrega el año", () => {
  assert.equal(F.amigable("2027-01-05", "10:00", NOW), "Martes 5 de enero de 2027, 10:00");
});

test("acepta timestamp ISO largo", () => {
  assert.equal(F.dia("2026-07-11T00:00:00", NOW), "Mañana");
});

test("día inválido devuelve cadena vacía", () => {
  assert.equal(F.amigable("14/07/2026", "10:00", NOW), "");
  assert.equal(F.amigable("", "10:00", NOW), "");
  assert.equal(F.amigable(null, null, NOW), "");
});

test("dia() sin hora funciona igual que amigable sin hora", () => {
  assert.equal(F.dia("2026-07-10", NOW), "Hoy");
  assert.equal(F.dia("2026-07-16", NOW), "Jueves 16 de julio");
});

test("larga() nunca es relativa — para texto guardado", () => {
  assert.equal(F.larga("2026-07-10", "14:40", NOW), "Viernes 10 de julio, 14:40");
  assert.equal(F.larga("2026-07-11", "09:00", NOW), "Sábado 11 de julio, 09:00");
  assert.equal(F.larga("2027-01-05", null, NOW), "Martes 5 de enero de 2027");
  assert.equal(F.larga("basura", "10:00", NOW), "");
});

test("relativo(): recién / minutos / horas / fecha amigable", () => {
  const now = new Date(2026, 6, 11, 14, 30, 0); // vie 11 jul 14:30
  assert.equal(F.relativo("2026-07-11T14:29:50", now), "recién");
  assert.equal(F.relativo("2026-07-11T14:10:00", now), "hace 20 min");
  assert.equal(F.relativo("2026-07-11T14:29:00", now), "hace 1 min");
  assert.equal(F.relativo("2026-07-11T11:30:00", now), "hace 3 h");
  // más de 6 h atrás → fecha amigable con hora
  assert.equal(F.relativo("2026-07-11T05:00:00", now), "Hoy, 05:00");
  assert.equal(F.relativo("2026-07-09T09:15:00", now), "Jueves 9 de julio, 09:15");
  assert.equal(F.relativo("basura", now), "");
});

test("delServidor(): el reloj del texto del server, nunca el huso del navegador", () => {
  const tz = process.env.TZ;
  process.env.TZ = "UTC"; // una compu del médico en UTC
  try {
    const now = new Date("2026-07-11T14:30:00-03:00");
    assert.equal(F.delServidor("2026-07-11T09:00:00-03:00", now), "Hoy, 09:00");
    assert.equal(F.delServidor("2026-07-12 18:40:00-03:00", now), "Mañana, domingo 12, 18:40");
    assert.equal(F.delServidor("2026-07-09T09:15:00-03:00", now), "Jueves 9 de julio, 09:15");
    assert.equal(F.delServidor("2026-07-09", now), "");
    assert.equal(F.delServidor(null, now), "");
  } finally {
    if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz;
  }
});

test("instanteServidor(): fresh is relative, older is the installation's day and hour on any clock", () => {
  const tz = process.env.TZ;
  process.env.TZ = "UTC"; // an administrator reading from another timezone
  try {
    const now = new Date("2026-07-11T22:30:00-03:00");
    assert.equal(F.instanteServidor("2026-07-11T22:10:00-03:00", now), "hace 20 min");
    assert.equal(F.instanteServidor("2026-07-11T19:30:00-03:00", now), "hace 3 h");
    // Six hours on: the text of the server, where relativo() prints the reader's 17:09.
    assert.equal(F.instanteServidor("2026-07-11T14:09:00-03:00", now), "Hoy, 14:09");
    assert.equal(F.relativo("2026-07-11T14:09:00-03:00", now).endsWith("17:09"), true);
    assert.equal(F.instanteServidor("2026-07-09T09:15:00-03:00", now), "Jueves 9 de julio, 09:15");
    assert.equal(F.instanteServidor("basura", now), "");
    assert.equal(F.instanteServidor(null, now), "");
  } finally {
    if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz;
  }
});

test("MCP «Último uso» (Mi cuenta): the installation's day and hour near midnight on a UTC clock", () => {
  const tz = process.env.TZ;
  process.env.TZ = "UTC"; // a browser (or a server) running in UTC
  try {
    // 00:30 UTC of the 14th is 21:30 of the 13th in the installation: a UTC read says the 14th.
    const now = new Date("2026-11-14T15:00:00Z");
    const shown = F.instanteServidor("2026-11-13T21:30:00-03:00", now);
    assert.ok(shown.endsWith("21:30"), shown);
    assert.ok(!shown.includes("00:30"), shown);
  } finally {
    if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz;
  }
  const src = readFileSync(join(ROOT, "static/platform/account.mjs"), "utf8");
  assert.match(src, /Dates\.instanteServidor\(j\.last_used\)/);
  assert.doesNotMatch(src, /Intl\.DateTimeFormat\([^)]*\)\.format\(new Date\(j\.last_used/);
});

// Eco de fecha tipeada EN PALABRAS (responsable del producto, 2026-07-12): "28/10/1978" obliga a
// adivinar cuál número es el mes; en palabras no hay ambigüedad posible.
test("nacimiento: fecha en palabras, sin día de la semana", () => {
  assert.equal(F.nacimiento("1978-10-28"), "28 de octubre de 1978");
});

test("nacimiento: día sin cero a la izquierda", () => {
  assert.equal(F.nacimiento("1959-11-09"), "9 de noviembre de 1959");
});

test("nacimiento: fecha inválida devuelve vacío", () => {
  assert.equal(F.nacimiento("no-es-fecha"), "");
  assert.equal(F.nacimiento(""), "");
});

// corta() — versión abreviada para los controles del admin (responsable del producto, 2026-07-22).
test("corta: hoy y mañana siguen diciéndose así", () => {
  assert.equal(F.corta("2026-07-10", "12:00", NOW), "Hoy, 12:00");
  assert.equal(F.corta("2026-07-11", "09:00", NOW), "Mañana, 09:00");
});

test("corta: el resto se abrevia (Mié 29 jul, 10:00)", () => {
  assert.equal(F.corta("2026-07-29", "10:00", NOW), "Mié 29 jul, 10:00");
  assert.equal(F.corta("2026-08-05", "10:20", NOW), "Mié 5 ago, 10:20");
});

test("corta: otro año lo dice; sin hora, sólo la fecha", () => {
  assert.equal(F.corta("2027-01-04", "08:00", NOW), "Lun 4 ene 2027, 08:00");
  assert.equal(F.corta("2026-07-29", "", NOW), "Mié 29 jul");
  assert.equal(F.corta("no-es-fecha", "10:00", NOW), "");
});

// cortaSemana() / diaSemana() / amigableSemana() — what the public site offers
// (ui review 2026-11-16): a day of the next six without its month, the seventh
// with it; today and tomorrow as corta() / diaFechado() say them.
test("cortaSemana: esta semana sin el mes, más lejos con él", () => {
  assert.equal(F.cortaSemana("2026-07-10", "12:00", NOW), "Hoy, 12:00");
  assert.equal(F.cortaSemana("2026-07-11", "09:00", NOW), "Mañana, 09:00");
  assert.equal(F.cortaSemana("2026-07-12", "09:00", NOW), "Dom 12, 09:00");
  assert.equal(F.cortaSemana("2026-07-16", "", NOW), "Jue 16");
  assert.equal(F.cortaSemana("2026-07-17", "08:00", NOW), "Vie 17 jul, 08:00");
  assert.equal(F.cortaSemana("no-es-fecha", "10:00", NOW), "");
});

// usability round 16, J4: on 29 Nov «Martes 1» read as a day of November
test("cortaSemana / diaSemana: a day of next month keeps its month", () => {
  const FIN = new Date("2026-11-29T15:00:00Z");
  assert.equal(F.cortaSemana("2026-12-01", "07:00", FIN), "Mar 1 dic, 07:00");
  assert.equal(F.diaSemana("2026-12-03", FIN), F.diaFechado("2026-12-03", FIN));
  assert.match(F.amigableSemana("2026-12-01", "07:00", FIN), /diciembre/);
  // the same month still goes without it
  assert.equal(F.cortaSemana("2026-11-25", "", new Date("2026-11-22T15:00:00Z")), "Mié 25");
});

test("diaSemana / amigableSemana: «Viernes 20», el séptimo día con su mes", () => {
  assert.equal(F.diaSemana("2026-07-11", NOW), F.diaFechado("2026-07-11", NOW));
  assert.equal(F.diaSemana("2026-07-14", NOW), "Martes 14");
  assert.equal(F.diaSemana("2026-07-17", NOW), F.diaFechado("2026-07-17", NOW));
  assert.equal(F.amigableSemana("2026-07-14", "15:20", NOW), "Martes 14, 15:20");
  assert.equal(F.amigableSemana("2026-07-10", "15:20", NOW), "Hoy, 15:20");
});

// cortaFija() — the day row already says «Hoy», so the date never repeats it.
test("cortaFija: today is the date, never «Hoy»; another year says it", () => {
  assert.equal(F.cortaFija("2026-07-10", NOW), "Vie 10 jul");
  assert.equal(F.cortaFija("2026-07-11", NOW), "Sáb 11 jul");
  assert.equal(F.cortaFija("2027-01-04", NOW), "Lun 4 ene 2027");
  assert.equal(F.cortaFija("no-es-fecha", NOW), "");
});

// cortaSinDia() — a narrow cell about a past visit: day and month, no weekday.
test("cortaSinDia: day and lowercase month, no weekday, never «Hoy»; another year says it", () => {
  assert.equal(F.cortaSinDia("2026-07-10", NOW), "10 jul");
  assert.equal(F.cortaSinDia("2026-11-27T12:00:00", NOW), "27 nov");
  assert.equal(F.cortaSinDia("2025-11-27", NOW), "27 nov 2025");
  assert.equal(F.cortaSinDia("no-es-fecha", NOW), "");
  assert.equal(F.cortaSinDia("", NOW), "");
});

// ---- multi-idioma (responsable del producto, 2026-08-04): el catálogo real + i18n.js real en un
// contexto vm — inglés NO es castellano con las palabras cambiadas (día y mes
// van capitalizados, sin "de"), y castellano sigue exactamente igual con el
// catálogo puesto (prueba que activar i18n no mueve el render por defecto).

test("inglés: hoy/mañana y el resto capitalizado, sin 'de'", () => {
  withLang("en", (EN) => {
    assert.equal(EN.amigable("2026-07-10", "14:40", NOW), "Today, 14:40");
    assert.equal(EN.amigable("2026-07-11", "09:00", NOW), "Tomorrow, Saturday 11, 09:00");
    assert.equal(EN.amigable("2026-07-14", "14:40", NOW), "Tuesday 14 July, 14:40");
    assert.equal(EN.amigable("2027-01-05", "10:00", NOW), "Tuesday 5 January 2027, 10:00");
  });
});

test("inglés: larga() siempre absoluta, corta() abrevia sin acentos castellanos", () => {
  withLang("en", (EN) => {
    assert.equal(EN.larga("2026-07-10", "14:40", NOW), "Friday 10 July, 14:40");
    assert.equal(EN.corta("2026-07-29", "10:00", NOW), "Wed 29 Jul, 10:00");
    assert.equal(EN.corta("2027-01-04", "08:00", NOW), "Mon 4 Jan 2027, 08:00");
  });
});

test("inglés: relativo() y nacimiento() en su propio orden de palabras", () => {
  withLang("en", (EN) => {
    const now = new Date(2026, 6, 11, 14, 30, 0);
    assert.equal(EN.relativo("2026-07-11T14:29:50", now), "just now");
    assert.equal(EN.relativo("2026-07-11T14:10:00", now), "20 min ago");
    assert.equal(EN.relativo("2026-07-11T14:29:00", now), "1 min ago");
    assert.equal(EN.relativo("2026-07-11T11:30:00", now), "3 h ago");
    assert.equal(EN.nacimiento("1978-10-28"), "28 October 1978");
  });
});

// Demo review 2026-11-29: a list of received requests says how long ago each
// one came in for the whole last day, then the short date.
test("hace(): how long ago for a day, then the short date", () => {
  const now = new Date(2026, 6, 11, 14, 30, 0);
  assert.equal(F.hace("2026-07-11T14:29:50", now), "recién");
  assert.equal(F.hace("2026-07-11T14:10:00", now), "hace 20 min");
  assert.equal(F.hace("2026-07-11T13:25:00", now), "hace 1 h");
  assert.equal(F.hace("2026-07-11T05:00:00", now), "hace 10 h");
  assert.equal(F.hace("2026-07-10T15:00:00", now), "hace 24 h");
  assert.equal(F.hace("2026-07-09T09:15:00", now), F.corta("2026-07-09", "09:15", now));
  assert.notEqual(F.hace("2026-07-09T09:15:00", now), "");
  assert.equal(F.hace("basura", now), "");
  withLang("en", (EN) => {
    assert.equal(EN.hace("2026-07-11T13:25:00", now), "1 h ago");
    assert.equal(EN.hace("2026-07-11T05:00:00", now), "10 h ago");
  });
});

// The product owner, 2026-11-29: a patient's last interview says how long
// ago at every distance, in short words — never «35 minutes ago».
test("antiguedad(): how long ago at every distance, short words", () => {
  const now = new Date(2026, 6, 11, 14, 30, 0);
  assert.equal(F.antiguedad("2026-07-11T14:29:50", now), "recién");
  assert.equal(F.antiguedad("2026-07-11T13:55:00", now), "hace 35 min");
  assert.equal(F.antiguedad("2026-07-11T11:30:00", now), "hace 3 h");
  assert.equal(F.antiguedad("2026-07-10T09:00:00", now), "ayer");
  assert.equal(F.antiguedad("2026-07-07T09:00:00", now), "hace 4 días");
  assert.equal(F.antiguedad("2026-07-02T09:00:00", now), "hace una semana");
  assert.equal(F.antiguedad("2026-06-20T09:00:00", now), "hace 3 semanas");
  assert.equal(F.antiguedad("2026-06-01T09:00:00", now), "hace un mes");
  assert.equal(F.antiguedad("2026-03-01T09:00:00", now), "hace 4 meses");
  assert.equal(F.antiguedad("2025-05-01T09:00:00", now), "el año pasado");
  assert.equal(F.antiguedad("2023-05-01T09:00:00", now), "hace 3 años");
  // the rounded number never reaches the next unit
  assert.equal(F.antiguedad("2026-07-11T13:30:20", now), "hace 1 h");
  assert.equal(F.antiguedad("2026-07-10T14:50:00", now), "ayer");
  // «ayer» and «el año pasado» are calendar words
  const domingo = new Date(2026, 6, 12, 8, 0, 0);
  assert.equal(F.antiguedad("2026-07-10T23:00:00", domingo), "hace 2 días");
  assert.equal(F.antiguedad("2024-12-01T09:00:00", new Date(2026, 0, 15, 9, 0, 0)), "hace 2 años");
  assert.equal(F.antiguedad("basura", now), "");
  assert.equal(F.antiguedad(null, now), "");
  withLang("en", (EN) => {
    assert.equal(EN.antiguedad("2026-07-11T13:55:00", now), "35 min ago");
    assert.equal(EN.antiguedad("2026-07-10T09:00:00", now), "yesterday");
    assert.equal(EN.antiguedad("2026-07-02T09:00:00", now), "a week ago");
    assert.equal(EN.antiguedad("2026-06-01T09:00:00", now), "a month ago");
    assert.equal(EN.antiguedad("2025-05-01T09:00:00", now), "last year");
  });
});

test("cortaServidor(): the short date of a server datetime, «Mañana» without its weekday", () => {
  const tz = process.env.TZ;
  process.env.TZ = "UTC";
  try {
    const now = new Date("2026-07-11T14:30:00-03:00"); // sáb 11 jul
    assert.equal(F.cortaServidor("2026-07-11T10:40:00-03:00", now), "Hoy, 10:40");
    assert.equal(F.cortaServidor("2026-07-12T08:20:00-03:00", now), "Mañana, 08:20");
    assert.equal(F.cortaServidor("2026-07-14 09:00:00-03:00", now), "Mar 14, 09:00");
    assert.equal(F.cortaServidor("2026-08-02T10:00:00-03:00", now), "Dom 2 ago, 10:00");
    assert.equal(F.cortaServidor("2026-07-12", now), "");
    withLang("en", (EN) => {
      assert.equal(EN.cortaServidor("2026-07-12T08:20:00-03:00", now), "Tomorrow, 08:20");
    });
  } finally {
    if (tz === undefined) delete process.env.TZ; else process.env.TZ = tz;
  }
});

test("castellano con el catálogo cargado: el render no se mueve un byte", () => {
  withLang("es", (ES) => {
    assert.equal(ES.amigable("2026-07-14", "14:40", NOW), "Martes 14 de julio, 14:40");
    assert.equal(ES.amigable("2027-01-05", "10:00", NOW), "Martes 5 de enero de 2027, 10:00");
    assert.equal(ES.corta("2026-07-29", "10:00", NOW), "Mié 29 jul, 10:00");
    assert.equal(ES.nacimiento("1978-10-28"), "28 de octubre de 1978");
  });
});
