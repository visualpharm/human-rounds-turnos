/* static/platform/dates.mjs — canonical ES module for Human Rounds date formatting.
   Browser and Node consumers import the same named functions. There is no
   compatibility global and no CommonJS wrapper.

   Regla (wizard-design, responsable del producto 2026-07-10): toda fecha/hora que lee una persona
   se escribe como la diría una persona —
     hoy      -> "Hoy, 14:40"
     mañana   -> "Mañana, miércoles 11, 14:40"  (con su día: «Mañana» solo
                 sobre las horas de la mañana se lee «a la mañana», 2026-11-10)
     resto   -> "Martes 14 de julio, 14:40"  (con año sólo si no es el actual)
   Nunca "mar 14/07 14:40" ni ISO. El cuadradito de calendario (dow/day/mon
   gráfico de listado.js) queda exento — esto es para fechas EN TEXTO.

   Multi-idioma (responsable del producto, 2026-08-04): día/mes/"Hoy"/"Mañana" salen del catálogo
   vía T() — inglés no es castellano con las palabras cambiadas, así que el
   ARMADO de la frase (orden de las piezas, "de" o no, mayúscula de mes) es
   también una clave de catálogo (`date.long`/`date.long_year`), no
   concatenación fija. Sin `window.SanaI18n` (node --test, o el panel admin
   que no inyecta catálogo) el fallback es exactamente el texto de siempre.

   API:
     amigable(diaIso, hora?, now?) -> "Mañana, miércoles 11, 14:40" | "" si el día no parsea
     diaFechado(diaIso, now?)      -> la parte de fecha de amigable() ("Hoy",
                                      "Mañana, miércoles 11", "Martes 14 de julio")
     corta(diaIso, hora?, now?)    -> "Hoy, 14:40" | "Mié 29 jul, 10:00" — versión
                                      abreviada para CONTROLES del admin (combos),
                                      donde la fecha entera no entra
     cortaSemana / diaSemana / amigableSemana(diaIso, hora?, now?) -> lo mismo
                                      que corta / diaFechado / amigable, pero un
                                      día de los próximos seis va sin el mes
                                      ("Vie 20, 15:20", "Viernes 20"): lo que el
                                      sitio público OFRECE en pantalla
     dia(diaIso, now?)             -> la palabra sola ("Mañana", "Martes 14 de julio")
                                      para comparar o recortar, no para escribir
     larga(diaIso, hora?, now?)    -> SIEMPRE absoluta ("Martes 14 de julio, 14:40",
                                      nunca "Hoy"/"Mañana") — para texto que se
                                      GUARDA y se lee días después (preferencia de
                                      turno, admin), donde lo relativo se pudre.
     delServidor(iso, now?)        -> amigable() de un datetime ISO del server, con
                                      SU reloj (el de la instalación), nunca el
                                      del navegador
     instanteServidor(iso, now?)   -> "hace 5 minutos" while fresh, then
                                      delServidor() — an instant the server
                                      reports, never on the reader's clock
   `now` es inyectable para tests (Date).

   "Hoy" y "Mañana" se cuentan en el huso de la INSTALACIÓN (America/Argentina/
   Buenos_Aires, el mismo valor que admin-queue.mjs), nunca con los getDate()
   del navegador: una compu en UTC o en otro país, cerca de medianoche,
   rotulaba "Hoy" un turno de mañana (y al revés). relativo() queda en la hora
   del navegador a propósito: arma el día con los componentes locales del
   timestamp, así que también compara contra el "hoy" local. */
"use strict";

  var I18n = await (
      (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
        ? import(window.SANA_STATIC["platform/i18n.mjs"])
        : import(new URL("./i18n.mjs", import.meta.url))
    );
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  // Number agreement through i18n.mjs tn() — «1 libre», never «1 libres».
  function Tn(key, n, vars, one, other) {
    if (I18n && I18n.tn) return I18n.tn(key, n, vars, one, other);
    var single = Number(n) === 1 && typeof one === "string", all = Object.assign({ n: n }, vars), text = T(single ? key + "_one" : key, null, single ? one : other);
    return Object.keys(all).reduce(function (s, k) { return s.split("{" + k + "}").join(String(all[k])); }, text);
  }

  // T() sólo sustituye {vars} cuando hay un SanaI18n real cargado (i18n.js
  // hace el applyVars adentro de i18n.t()); en `node --test` no hay `window`
  // en absoluto, así que la rama tonta de T() devuelve el fallback TAL CUAL.
  // Por eso el ARMADO (day/n/month/year) siempre se pide con vars=null —
  // trae la plantilla cruda en los dos casos — y esta función hace la
  // sustitución acá mismo, así el resultado es el mismo con o sin catálogo.
  function fmt(template, vars) {
    var out = template;
    for (var k in vars) {
      if (Object.prototype.hasOwnProperty.call(vars, k)) {
        out = out.split("{" + k + "}").join(String(vars[k]));
      }
    }
    return out;
  }

  // Nombres CANÓNICOS (castellano) — quedan como fallback de T() y como base
  // de los índices (getDay()/getMonth()), nunca como el texto final si hay
  // catálogo cargado.
  var DIAS = ["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"];
  var MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
  var DIAS_CORTOS = ["Dom", "Lun", "Mar", "Mié", "Jue", "Vie", "Sáb"];
  var MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun",
    "jul", "ago", "sep", "oct", "nov", "dic"];
  // getDay(): 0=domingo … 6=sábado — mismo orden que las claves date.day.*
  var DAY_KEYS = ["sun", "mon", "tue", "wed", "thu", "fri", "sat"];

  function dayName(getDayIndex) {
    return T("date.day." + DAY_KEYS[getDayIndex], null, DIAS[getDayIndex]);
  }

  function dayShort(getDayIndex) {
    return T("date.day_short." + DAY_KEYS[getDayIndex], null, DIAS_CORTOS[getDayIndex]);
  }

  function monthFull(monthIndex) { // 0-11
    return T("date.month_full." + (monthIndex + 1), null, MESES[monthIndex]);
  }

  function monthShort(monthIndex) { // 0-11
    return T("date.month." + (monthIndex + 1), null, MESES_CORTOS[monthIndex]);
  }

  // "2026-07-14" -> Date local (mediodía, para esquivar cambios de huso). null si no parsea.
  function parseIso(diaIso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(diaIso == null ? "" : diaIso));
    if (!m) return null;
    var d = new Date(+m[1], +m[2] - 1, +m[3], 12, 0, 0);
    return isNaN(d.getTime()) ? null : d;
  }

  // El huso de la instalación (core/tz.py). Mismo literal que admin-queue.mjs:
  // el cliente no recibe el nombre del server.
  var HUSO = "America/Argentina/Buenos_Aires";

  // "Hoy" de la instalación como Date local al mediodía (mismo formato que
  // parseIso, así sameDay/getDate/getFullYear comparan el mismo calendario).
  // Si Intl no resuelve el huso cae al reloj del navegador, como antes.
  function hoyInstalacion(now) {
    var t = now instanceof Date ? now : new Date();
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: HUSO, year: "numeric", month: "2-digit", day: "2-digit"
      }).formatToParts(t);
      var v = {};
      for (var i = 0; i < parts.length; i++) v[parts[i].type] = +parts[i].value;
      if (v.year && v.month && v.day) return new Date(v.year, v.month - 1, v.day, 12, 0, 0);
    } catch (e) { /* sin Intl: reloj del navegador */ }
    return new Date(t.getTime());
  }

  // "Hoy" de la instalación como "YYYY-MM-DD" (lo que la mesa ofrece como día de hoy).
  function hoyIsoInstalacion(now) {
    var d = hoyInstalacion(now), p = function (n) { return String(n).length < 2 ? "0" + n : "" + n; };
    return d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
  }

  // El reloj de pared de la instalación en este instante como Date LOCAL: sus
  // getDay()/getHours()/getMinutes()/getDate() leen la hora de Pinamar aunque el
  // navegador esté en otro huso (hours.mjs saca de acá "abierto ahora"). Sólo para leer
  // componentes, nunca para comparar instantes. Sin Intl, el reloj del navegador.
  function ahoraInstalacion(now) {
    var t = now instanceof Date ? now : new Date();
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: HUSO, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit"
      }).formatToParts(t);
      var v = {};
      for (var i = 0; i < parts.length; i++) v[parts[i].type] = +parts[i].value;
      if (v.year && v.month && v.day) return new Date(v.year, v.month - 1, v.day, v.hour, v.minute, 0);
    } catch (e) { /* sin Intl: reloj del navegador */ }
    return new Date(t.getTime());
  }

  // Desfase de la instalación (ms, positivo al este de UTC) en el instante `ms`;
  // null si Intl no resuelve el huso.
  function desfaseInstalacion(ms) {
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: HUSO, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit", second: "2-digit"
      }).formatToParts(new Date(ms));
      var v = {};
      for (var i = 0; i < parts.length; i++) v[parts[i].type] = +parts[i].value;
      return Date.UTC(v.year, v.month - 1, v.day, v.hour, v.minute, v.second) - Math.floor(ms / 1000) * 1000;
    } catch (e) { return null; }
  }

  // conHusoInstalacion("2026-10-26T07:00") -> "2026-10-26T07:00:00-03:00": una hora de
  // pared de la INSTALACIÓN (la agenda, un datetime-local de la mesa) con el desfase de
  // la instalación en ese momento, nunca el del navegador. Con el del navegador una compu
  // en UTC mandaba "07:00+00:00" = las 04:00 en Pinamar. El desfase se toma en el
  // instante resultante (sirve también con horario de verano). Sin Intl, o con un valor
  // que no es fecha-hora, devuelve null y quien llama decide.
  function conHusoInstalacion(local) {
    var m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/.exec(String(local == null ? "" : local));
    if (!m) return null;
    var pared = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +(m[6] || 0));
    var off = desfaseInstalacion(pared);
    if (off === null) return null;
    off = desfaseInstalacion(pared - off);
    if (off === null) return null;
    var min = Math.round(off / 60000), a = Math.abs(min);
    var p = function (n) { return String(n).length < 2 ? "0" + n : "" + n; };
    return m[1] + "-" + m[2] + "-" + m[3] + "T" + m[4] + ":" + m[5] + ":" + (m[6] || "00")
      + (min >= 0 ? "+" : "-") + p(Math.floor(a / 60)) + ":" + p(a % 60);
  }

  // paredInstalacion("2026-10-27T01:00:00Z") -> {dia: "2026-10-26", hora: "22:00"}: el día y
  // la hora de un instante en el reloj de la INSTALACIÓN, para MOSTRAR un datetime del server
  // (con desfase o Z) sin pasar por los getHours() del navegador. Sin desfase el texto ya es
  // hora de pared de la instalación y se lee literal. null si no parsea.
  function paredInstalacion(iso) {
    var s = String(iso == null ? "" : iso).replace(" ", "T");
    var m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}(:?\d{2})?)?$/.exec(s);
    if (!m) return null;
    if (!m[5]) return { dia: m[1], hora: m[2] };
    // "+00" (Postgres) -> "+00:00": Date no lee el desfase de sólo horas.
    var t = new Date(m[6] || m[5] === "Z" ? s : s + ":00").getTime();
    if (isNaN(t)) return null;
    try {
      var parts = new Intl.DateTimeFormat("en-CA", {
        timeZone: HUSO, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
        hour: "2-digit", minute: "2-digit"
      }).formatToParts(new Date(t));
      var v = {};
      for (var i = 0; i < parts.length; i++) v[parts[i].type] = parts[i].value;
      return { dia: v.year + "-" + v.month + "-" + v.day, hora: v.hour + ":" + v.minute };
    } catch (e) { return null; }
  }

  // El "hoy" del calendario LOCAL del navegador — sólo para relativo().
  function hoyLocal(now) {
    return new Date((now instanceof Date ? now : new Date()).getTime());
  }

  function sameDay(a, b) {
    return a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
  }

  // Día + mes en palabras, con año si hace falta — la MISMA clave de catálogo
  // que site_schedule._friendly_date, para que el server (SSR) y el cliente
  // (re-render de listing.js) digan exactamente lo mismo en cualquier idioma.
  function longDate(d, hoy) {
    var day = dayName(d.getDay()), n = d.getDate(), month = monthFull(d.getMonth());
    if (d.getFullYear() !== hoy.getFullYear()) {
      var tplY = T("date.long_year", null, "{day} {n} de {month} de {year}");
      return fmt(tplY, { day: day, n: n, month: month, year: d.getFullYear() });
    }
    var tpl = T("date.long", null, "{day} {n} de {month}");
    return fmt(tpl, { day: day, n: n, month: month });
  }

  function diaDesde(diaIso, hoy) {
    var d = parseIso(diaIso);
    if (!d) return "";
    if (sameDay(d, hoy)) return T("date.today", null, "Hoy");
    var man = new Date(hoy.getTime());
    man.setDate(man.getDate() + 1);
    if (sameDay(d, man)) return T("date.tomorrow", null, "Mañana");
    return longDate(d, hoy);
  }

  function dia(diaIso, now) {
    return diaDesde(diaIso, hoyInstalacion(now));
  }

  // diaFechado(diaIso, now?) -> "Hoy" | "Mañana, miércoles 11" | "Jueves 12 de
  // noviembre". Lo que se le ESCRIBE al paciente: un «Mañana» a secas sobre
  // las horas de la mañana se lee como «a la mañana» (plan 2026-11-10), así
  // que mañana siempre lleva su día y su número. dia() sigue devolviendo la
  // palabra sola: hay quien la compara con date.tomorrow o corta su primera
  // palabra para una pastilla. Gemelo: site_schedule._friendly_date.
  function diaFechado(diaIso, now) {
    var base = dia(diaIso, now);
    if (base !== T("date.tomorrow", null, "Mañana")) return base;
    var d = parseIso(diaIso);
    var day = dayName(d.getDay());
    var tpl = T("date.tomorrow_dated", null, "Mañana, {day_lower} {n}");
    return fmt(tpl, { day: day, day_lower: day.charAt(0).toLowerCase() + day.slice(1), n: d.getDate() });
  }

  // Japanese and Chinese write a short date month first and the weekday last,
  // as Intl.DateTimeFormat gives it (ja «11月24日(火)», zh «11月24日周二»);
  // every other language keeps «Mar 24 nov». Code, not a catalog key: the
  // ja/zh catalogs are generated, and a new shape key would be re-translated
  // for every language. Applies only when the catalog has the month (the
  // pieces are CJK). The hour follows a space, not «, » (Intl: «11月24日(火)
  // 17:00»). Twin: site_schedule._SHORT_SHAPES.
  var FORMAS_CORTAS = {
    ja: { mes: "{month}{n}日({day})", anio: "{year}年{month}{n}日({day})", semana: "{n}日({day})", hora: " ",
      sinDia: "{month}{n}日", sinDiaAnio: "{year}年{month}{n}日" },
    zh: { mes: "{month}{n}日{day}", anio: "{year}年{month}{n}日{day}", semana: "{n}日{day}", hora: " ",
      sinDia: "{month}{n}日", sinDiaAnio: "{year}年{month}{n}日" }
  };

  function formaActiva() {
    var lang = String(I18n && I18n.activeLang ? I18n.activeLang() : "es").split("-")[0];
    var forma = FORMAS_CORTAS[lang];
    return forma && T("date.month.1", null, "") ? forma : null;
  }

  // «Mar 24 nov» | «Mar 24 nov 2027» | «Mar 24» (conMes false) — the short
  // date's pieces in the active language's order (forma: formaActiva()).
  function formaCorta(d, conMes, conAnio, forma) {
    var vars = { day: dayShort(d.getDay()), n: d.getDate(), month: monthShort(d.getMonth()), year: d.getFullYear() };
    if (forma) return fmt(!conMes ? forma.semana : conAnio ? forma.anio : forma.mes, vars);
    if (!conMes) return vars.day + " " + vars.n;
    return vars.day + " " + vars.n + " " + vars.month + (conAnio ? " " + vars.year : "");
  }

  // The short date and its hour: «Mar 24 nov, 17:00» | «11月24日(火) 17:00».
  function conHoraCorta(base, hora, forma) {
    var h = String(hora == null ? "" : hora).trim();
    return h ? base + (forma ? forma.hora : ", ") + h : base;
  }

  // corta(diaIso, hora?, now?) -> "Hoy, 12:00" | "Mié 29 jul, 10:00".
  // Misma voz que amigable() pero abreviada, para CONTROLES del admin donde la
  // fecha entera ("Miércoles 29 de julio, 10:00") obliga a un combo enorme y
  // empuja Aprobar/Rechazar a otra línea (responsable del producto, 2026-07-22). Es para el panel
  // interno: al paciente se le sigue escribiendo la fecha completa. Sin "de"
  // entre las piezas en NINGÚN idioma; el orden de las piezas lo pone
  // formaCorta() (ja/zh: mes, día, día de la semana — FORMAS_CORTAS).
  function corta(diaIso, hora, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    var forma = formaActiva();
    var hoy = hoyInstalacion(now);
    var man = new Date(hoy.getTime());
    man.setDate(man.getDate() + 1);
    var base;
    if (sameDay(d, hoy)) base = T("date.today", null, "Hoy");
    else if (sameDay(d, man)) base = T("date.tomorrow", null, "Mañana");
    else base = formaCorta(d, true, d.getFullYear() !== hoy.getFullYear(), forma);
    return conHoraCorta(base, hora, forma);
  }

  // What the public site OFFERS on screen (a booking button, a list row, the
  // wizard's grid): a day of the next six is named without its month — the
  // weekday and the number already say which one — further on with it
  // (ui review 2026-11-16: one month rule on the whole site). The panel and
  // what is read days later (a mail, the account's history) keep corta() /
  // amigable() / larga(). Twins: site_schedule._short_date(week=True),
  // _friendly_date(week=True).
  function enSemana(d, now) {
    var hoy = hoyInstalacion(now);
    var dias = Math.round((Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) -
      Date.UTC(hoy.getFullYear(), hoy.getMonth(), hoy.getDate())) / 864e5);
    // a day of next month keeps its month: on 29 Nov «Martes 1» read as a
    // day of November (usability round 16, J4; twin of site_schedule)
    return dias >= 2 && dias <= 6 && d.getMonth() === hoy.getMonth();
  }

  // "Hoy, 12:00" | "Mañana, 12:00" | "Vie 20, 15:20" | "Mié 2 dic, 10:00".
  function cortaSemana(diaIso, hora, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    if (!enSemana(d, now)) return corta(diaIso, hora, now);
    // corta()'s own shape, not date.weekday_n (full weekdays: «Freitag, 20.»)
    var forma = formaActiva();
    return conHoraCorta(formaCorta(d, false, false, forma), hora, forma);
  }

  // "Hoy" | "Mañana, martes 17" | "Viernes 20" | "Miércoles 2 de diciembre".
  function diaSemana(diaIso, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    if (!enSemana(d, now)) return diaFechado(diaIso, now);
    return fmt(T("date.weekday_n", null, "{day} {n}"), { day: dayName(d.getDay()), n: d.getDate() });
  }

  function amigableSemana(diaIso, hora, now) {
    var base = diaSemana(diaIso, now);
    if (!base) return "";
    var h = String(hora == null ? "" : hora).trim();
    return h ? base + ", " + h : base;
  }

  // "dom 8 nov" always, never "Hoy": for a control that already says «Hoy»
  // next to the date (the product owner, 2026-11-08: «Hoy» once on the day row).
  function cortaFija(diaIso, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    return formaCorta(d, true, d.getFullYear() !== hoyInstalacion(now).getFullYear(), formaActiva());
  }

  // "27 nov" | "27 nov 2025" | «11月27日»: the short date without its weekday,
  // for a narrow list cell that only dates a row (an animal's latest visit).
  // Always the date, never «Hoy»; the year only when it is not this one. Same
  // month names and order as corta(); the CJK shape is in FORMAS_CORTAS.
  function cortaSinDia(diaIso, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    var conAnio = d.getFullYear() !== hoyInstalacion(now).getFullYear();
    var vars = { n: d.getDate(), month: monthShort(d.getMonth()), year: d.getFullYear() };
    var forma = formaActiva();
    if (forma) return fmt(conAnio ? forma.sinDiaAnio : forma.sinDia, vars);
    return vars.n + " " + vars.month + (conAnio ? " " + vars.year : "");
  }

  function amigable(diaIso, hora, now) {
    var base = diaFechado(diaIso, now);
    if (!base) return "";
    var h = String(hora == null ? "" : hora).trim();
    return h ? base + ", " + h : base;
  }

  // pasada(diaIso, now?) -> "2 de octubre" | "2 de octubre de 2025": la fecha de
  // algo que YA pasó, sin día de la semana ni hora (responsable del producto, 2026-11-04: «para los
  // pasados sin hora, simplemente "2 de octubre"»); con año sólo si no es el
  // actual. Mismo armado que nacimiento(): una clave de catálogo por forma.
  // Lo de HOY que ya pasó dice «Hoy», como corta() y como el turno de al lado
  // que todavía no llegó («Hoy, 17:00»): una misma fecha no se escribe de dos
  // maneras según el ancho de la pantalla.
  function pasada(diaIso, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    var hoy = hoyInstalacion(now);
    if (sameDay(d, hoy)) return T("date.today", null, "Hoy");
    if (d.getFullYear() !== hoy.getFullYear()) {
      return fmt(T("date.past_year", null, "{n} de {month} de {year}"),
        { n: d.getDate(), month: monthFull(d.getMonth()), year: d.getFullYear() });
    }
    return fmt(T("date.past", null, "{n} de {month}"), { n: d.getDate(), month: monthFull(d.getMonth()) });
  }

  function larga(diaIso, hora, now) {
    var d = parseIso(diaIso);
    if (!d) return "";
    var base = longDate(d, hoyInstalacion(now));
    var h = String(hora == null ? "" : hora).trim();
    return h ? base + ", " + h : base;
  }

  // «hace 35 min» / «hace 3 h»: the short words, in every list of the panel
  // and the site (the product owner, 2026-11-29: «35 minutes ago» is too long).
  function minutosAtras(diff) {
    var m = Math.max(1, Math.round(diff / 60));
    return Tn("date.minutes_ago", m, { m: m }, "hace {n} min", "hace {m} min");
  }
  function horasAtras(diff) {
    var h = Math.max(1, Math.round(diff / 3600));
    return Tn("date.hours_ago", h, { h: h }, "hace {n} h", "hace {h} h");
  }

  // antiguedad(iso, now) — how long ago, at every distance, for a list cell
  // that dates something the reader compares at a glance (a patient's last
  // interview): «recién», «hace 35 min», «hace 3 h», «ayer», «hace 4 días»,
  // «hace una semana», «hace 3 meses», «el año pasado», «hace 3 años». Never
  // a clock date: the doctor asked how long, not when (2026-11-29).
  function antiguedad(iso, now) {
    var d = new Date(String(iso == null ? "" : iso).replace(" ", "T"));
    if (isNaN(d.getTime())) return "";
    var ahora = now instanceof Date ? now : new Date();
    var diff = Math.round((ahora.getTime() - d.getTime()) / 1000);
    if (diff < 0) diff = 0;
    if (diff < 45) return T("date.just_now", null, "recién");
    // The cut-offs sit where the rounded number would reach the next unit:
    // never «hace 60 min» or «hace 24 h».
    if (diff < 3570) return minutosAtras(diff);
    if (diff < 23.5 * 3600) return horasAtras(diff);
    // «ayer» and «el año pasado» name a calendar day and year, so the day
    // count is of calendar days (Friday 23:00 read on Sunday is two days).
    var dias = Math.round((new Date(ahora.getFullYear(), ahora.getMonth(), ahora.getDate()).getTime()
      - new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()) / 86400000);
    if (dias < 1) dias = 1;
    if (dias < 2) return T("date.yesterday_ago", null, "ayer");
    if (dias < 7) return Tn("date.days_ago", dias, { d: dias }, "hace {n} día", "hace {d} días");
    if (dias < 30) {
      var w = Math.floor(dias / 7);
      return Tn("date.weeks_ago", w, { w: w }, "hace una semana", "hace {w} semanas");
    }
    var anios = ahora.getFullYear() - d.getFullYear();
    if (dias < 365 && anios < 2) {
      var mo = Math.min(11, Math.max(1, Math.floor(dias / 30)));
      return Tn("date.months_ago", mo, { mo: mo }, "hace un mes", "hace {mo} meses");
    }
    if (anios < 2) return T("date.last_year_ago", null, "el año pasado");
    var y = anios;
    return Tn("date.years_ago", y, { y: y }, "hace {n} año", "hace {y} años");
  }

  // relativo(iso, now) — "recién" / "hace 20 min" / "hace 3 h" y, más
  // atrás, la fecha amigable con hora ("Hoy, 14:09" / "Martes 14 de julio,
  // 14:09"). Para timestamps que se LEEN al momento (ej: "Solicitado …"), no
  // para fechas que se guardan y se releen días después (esas usan larga()).
  // El orden de las palabras ("hace 20 minutos" vs "20 minutes ago") es
  // distinto por idioma, así que cada tramo es su propia clave de catálogo
  // (una para singular, una para plural — inglés no necesita más).
  function relativo(iso, now) {
    var d = new Date(String(iso == null ? "" : iso).replace(" ", "T"));
    if (isNaN(d.getTime())) return "";
    var ahora = now instanceof Date ? now : new Date();
    var diff = Math.round((ahora.getTime() - d.getTime()) / 1000);
    if (diff < 0) diff = 0;
    if (diff < 45) return T("date.just_now", null, "recién");
    if (diff < 5400) return minutosAtras(diff);
    if (diff < 6 * 3600) return horasAtras(diff);
    var p = function (n) { return String(n).length < 2 ? "0" + n : "" + n; };
    var diaIso = d.getFullYear() + "-" + p(d.getMonth() + 1) + "-" + p(d.getDate());
    var base = diaDesde(diaIso, hoyLocal(ahora));
    var hm = p(d.getHours()) + ":" + p(d.getMinutes());
    return base ? base + ", " + hm : "";
  }

  // delServidor(iso, now) -> amigable() de un datetime ISO que mandó el SERVER
  // ("2026-10-25T09:00:00-03:00"). El server ya lo escribe en el huso de la
  // instalación (tz.py), así que el día y la hora se leen literales del texto
  // y nunca pasan por Date: una compu del médico en UTC leía 12:00 para un
  // turno de las 09:00. NO sirve para un "Z"/UTC armado en el cliente
  // (toISOString) — eso sigue yendo por relativo(). "" si no parsea.
  function delServidor(iso, now) {
    var m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(String(iso == null ? "" : iso));
    return m ? amigable(m[1], m[2], now) : "";
  }

  // cortaServidor(iso, now) -> cortaSemana() of a server datetime, read off
  // its text like delServidor(): «Mañana, 08:20», «Hoy, 10:40», «Vie 4,
  // 09:00», «Mié 2 dic, 10:00». For a list cell of the panel that says when
  // something comes next: «Mañana» needs no weekday there (the product
  // owner, 2026-11-29: «just tomorrow 8:20»), and a short date keeps the
  // row on one line. "" if it does not parse.
  function cortaServidor(iso, now) {
    var m = /^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})/.exec(String(iso == null ? "" : iso));
    return m ? cortaSemana(m[1], m[2], now) : "";
  }

  // instanteServidor(iso, now) — an instant the SERVER reports with the
  // installation's offset («the last transmission to HSI»): «hace 5 minutos»
  // while it is fresh — a difference between two instants, the same on every
  // clock — and from six hours on the installation's own day and hour
  // (delServidor), where relativo() would print the reader's: a hospital
  // administrator abroad read «Hoy, 17:09» for a transmission of 14:09.
  function instanteServidor(iso, now) {
    var d = new Date(String(iso == null ? "" : iso).replace(" ", "T"));
    if (isNaN(d.getTime())) return "";
    var ahora = now instanceof Date ? now : new Date();
    return ahora.getTime() - d.getTime() < 6 * 3600 * 1000 ? relativo(iso, ahora) : delServidor(iso, ahora);
  }

  // hace(iso, now) — when something ARRIVED, for a list read at a glance
  // (the requests queue's «Recibida»): «hace 20 minutos», «hace 2 horas» for
  // a whole day, then the installation's short date and hour («Sáb 28 nov,
  // 14:09»). A day of clock times («Hoy, 14:09») made the desk subtract to
  // learn how long a request has waited (the product owner, 2026-11-29).
  function hace(iso, now) {
    var d = new Date(String(iso == null ? "" : iso).replace(" ", "T"));
    if (isNaN(d.getTime())) return "";
    var ahora = now instanceof Date ? now : new Date();
    var diff = Math.round((ahora.getTime() - d.getTime()) / 1000);
    if (diff < 3300) return relativo(iso, ahora);
    if (diff < 24 * 3600) return horasAtras(diff);
    var w = paredInstalacion(iso);
    return (w && corta(w.dia, w.hora, ahora)) || relativo(iso, ahora);
  }

  // nacimiento(iso) -> "28 de octubre de 1978". El eco de una fecha que la
  // persona TIPEÓ se escribe en palabras (responsable del producto, 2026-07-12): con "28/10/1978"
  // sigue teniendo que adivinar cuál número es el mes. Sin día de la semana:
  // en una fecha de nacimiento no aporta nada.
  function nacimiento(diaIso) {
    var d = parseIso(diaIso);
    if (!d) return "";
    var tpl = T("date.birth", null, "{n} de {month} de {year}");
    return fmt(tpl, { n: d.getDate(), month: monthFull(d.getMonth()), year: d.getFullYear() });
  }

export { amigable, amigableSemana, corta, cortaFija, cortaSemana, cortaSinDia, dia, diaFechado, diaSemana, larga, pasada, relativo,
  hace, antiguedad, delServidor, cortaServidor, instanteServidor, nacimiento, hoyIsoInstalacion, conHusoInstalacion, paredInstalacion,
  ahoraInstalacion };
export default { amigable, amigableSemana, corta, cortaFija, cortaSemana, cortaSinDia, dia, diaFechado, diaSemana, larga, pasada,
  relativo, hace, antiguedad, delServidor, cortaServidor, instanteServidor, nacimiento, hoyIsoInstalacion, conHusoInstalacion,
  paredInstalacion, ahoraInstalacion };
