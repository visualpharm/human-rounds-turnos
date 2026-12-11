/* modules/turnos/service-logic.mjs — la lógica pura del asistente de la página de servicio.
   Todo lo que service.mjs calcula SIN tocar el DOM ni el estado de su cierre: nombres, la
   preparación de un estudio, la agenda de un turno que se mueve, el límite de turnos, el
   texto del aviso del hold. Cada función recibe lo que lee como argumento (el turno que se
   mueve, el wiz, los textos ya traducidos por T) y devuelve un valor: por eso un test de
   node la ejecuta tal cual (tests/service-logic.test.mjs) y el navegador no hace falta.
   service.mjs la recibe en boot({logic}) igual que el control de subida: la importa el
   arranque de la página por su URL con huella (un import relativo pediría el archivo sin
   huella, que una puesta en marcha cambia debajo de una página vieja). */

/* ---------------------------------------------------------------- texto */
export function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
  });
}
export function normTxt(s) {
  return String(s == null ? "" : s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
}
/* Two names of the same thing, as the server compares them (site_base._norm_name):
   case and accents folded, edges trimmed. Nothing is the same as nothing. */
export function mismoNombre(a, b) {
  var x = normTxt(a).trim();
  return !!x && x === normTxt(b).trim();
}
/* The same person by name: accents and case folded, never two empty names. */
export function mismaPersona(a, b) {
  var x = normTxt(a);
  return !!x && x === normTxt(b);
}
/* "APELLIDO, Nombre" (la forma más común en órdenes AR) o "Nombre Apellido". */
export function splitNombre(full) {
  full = String(full || "").trim();
  if (!full) return { nombre: "", apellido: "" };
  if (full.indexOf(",") >= 0) {
    var p = full.split(",");
    return { apellido: p[0].trim(), nombre: p.slice(1).join(",").trim() };
  }
  var t = full.split(/\s+/);
  if (t.length === 1) return { nombre: t[0], apellido: "" };
  return { nombre: t[0], apellido: t.slice(1).join(" ") };
}
export function normPhone(s) {
  s = String(s || "").trim();
  if (!s) return "";
  var plus = s.charAt(0) === "+" ? "+" : "";
  return plus + s.replace(/[^\d]/g, "");
}
/* Vacío si la persona no tiene nombre (una cuenta del portal todavía no lo tiene). */
export function personName(u) {
  return [u.nombre, u.apellido].filter(Boolean).join(" ").trim();
}
/* The age range of a service as one comparable string: two services with the same
   range are equivalent for the center picker. */
export function ageSignature(s) {
  var e = (s && s.edad) || {};
  return String(e.min == null ? "" : e.min) + ":" + String(e.max == null ? "" : e.max);
}
/* A service with an age limit: min or max set. */
export function conLimiteDeEdad(servicio) {
  var e = (servicio && servicio.edad) || {};
  return e.min != null || e.max != null;
}
/* The species the service is for, read from the catalog field `especie` and from
   nothing else; "" when the catalog does not say. */
export function especieDelServicio(servicio) {
  var e = String((servicio && servicio.especie) || "").toLowerCase();
  return e === "perro" || e === "gato" ? e : "";
}
/* The Spanish word for a number of seconds, read aloud: a sentence, not a stopwatch. */
var UNIDADES = ["cero", "un", "dos", "tres", "cuatro", "cinco", "seis", "siete", "ocho",
  "nueve", "diez", "once", "doce", "trece", "catorce", "quince", "dieciséis", "diecisiete",
  "dieciocho", "diecinueve", "veinte", "veintiún", "veintidós", "veintitrés", "veinticuatro",
  "veinticinco", "veintiséis", "veintisiete", "veintiocho", "veintinueve"];
var DECENAS = { 30: "treinta", 40: "cuarenta", 50: "cincuenta", 60: "sesenta" };
export function enLetras(n) {
  if (n < 30) return UNIDADES[n] || String(n);
  var d = Math.floor(n / 10) * 10, u = n % 10;
  var base = DECENAS[d] || String(d);
  return u ? base + " y " + UNIDADES[u] : base;
}
export function segundosTexto(n) {
  return enLetras(n) + (n === 1 ? " segundo" : " segundos");
}
/* Seconds left of the slot hold, null when no hold or no chosen time. `ahora`: ms. */
export function holdRestante(wiz, ahora) {
  if (!wiz.holdHasta || !wiz.slotDia || !wiz.slotHora) return null;
  return Math.max(0, Math.round((wiz.holdHasta - ahora) / 1000));
}
export var AVISO_SEG = 60;
/* The second line of the send button: empty almost always; in the last minute it says how long
   the time stays saved, and when it expires it says so — the send is tried anyway. `T` is the
   wizard's translator. */
export function holdAvisoTexto(left, T) {
  if (left == null || left > AVISO_SEG) return "";
  if (left <= 0) return T("service.hold.expired", null, "Se venció la reserva del horario — probá igual");
  return T("service.hold.remaining", { seg: segundosTexto(left) }, "Te guardamos el horario {seg} más");
}

/* ---------------------------------------------------------------- preparación */
/* Collecting results needs no fasting and no referral (twin of site_preparation.picks_up_results). */
export function picksUpResults(text) {
  return /\b(entrega|retiro|retirar|retirada)\b.{0,30}\bresultado/.test(normTxt(text));
}
/* The keyword starts a word of the text: «tac» is not inside «rehabilitacion» (twin of
   prep_model.keyword_in). Every occurrence is tried, not only the first. */
export function keywordIn(k, t) {
  if (!k) return false;
  for (var i = t.indexOf(k); i >= 0; i = t.indexOf(k, i + 1)) {
    if (i === 0 || !/[a-z0-9]/.test(t.charAt(i - 1))) return true;
  }
  return false;
}
/* A guide is for people or for animals, never both (twin of site_preparation._prep_match): one with
   `animales` is matched only for a service of an animals center, and such a service matches no other.
   The longest matching keyword wins. */
export function matchPrep(prepData, text, animales) {
  var t = normTxt(text);
  if (!t || !prepData || picksUpResults(text)) return null;
  var best = null, bestLen = 0;
  prepData.forEach(function (e) {
    if (!!e.animales !== !!animales) return;
    (e.match || []).forEach(function (kw) {
      var k = normTxt(kw);
      if (keywordIn(k, t) && k.length > bestLen) { best = e; bestLen = k.length; }
    });
  });
  return best;
}
/* The catalog's generic entries carry a note for the matcher in parentheses («Ecografía (tipo no
   especificado)») that a patient should not read in a heading (twin of site_preparation._prep_title). */
export function prepTitle(nombre) {
  return String(nombre == null ? "" : nombre)
    .replace(/\s*\((?:[^()]*\bno especificad[oa]\b[^()]*|[^()]*\bsin especificar\b[^()]*)\)\s*$/i, "").trim();
}
/* Elige el estudio a preparar: lo que dice la orden (rule 8: gana el documento) y si no, el
   servicio de la página. */
export function prepFor(prepData, wiz, servicio, animales) {
  if (animales) return matchPrep(prepData, servicio && servicio.nombre, true);
  if (servicio && picksUpResults(servicio.nombre)) return null;
  var det = wiz && wiz.ai && wiz.ai.campos && wiz.ai.campos.especialidad && wiz.ai.campos.especialidad.valor;
  return matchPrep(prepData, det) || matchPrep(prepData, servicio && servicio.nombre);
}

/* ---------------------------------------------------------------- red */
/* A promise with a deadline: rejects after `ms` when it has not settled (and runs `alVencer`, which
   aborts the request). */
export function conPlazo(promesa, ms, alVencer) {
  var timer;
  var plazo = new Promise(function (_ok, no) {
    timer = setTimeout(function () {
      if (alVencer) { try { alVencer(); } catch (_) { /* aborting is best effort */ } }
      no(new Error("timeout " + ms));
    }, ms);
  });
  return Promise.race([promesa, plazo]).then(
    function (v) { clearTimeout(timer); return v; },
    function (e) { clearTimeout(timer); throw e; });
}
/* The agenda of a service: one request with a short deadline and, when it fails, hangs or the server
   answers 5xx, ONE more a moment later with a long one (`plazo2Ms`); a second failure rejects. A 4xx is
   an answer (an empty agenda), never retried. */
export function pedirSlots(url, pedir, plazoMs, pausaMs, plazo2Ms) {
  function una(ms) {
    var ctl = typeof AbortController !== "undefined" ? new AbortController() : null;
    return conPlazo(pedir(url, { credentials: "include", signal: ctl ? ctl.signal : undefined })
      .then(function (r) {
        if (r.status >= 500) throw new Error("slots " + r.status);
        return r.ok ? r.json().catch(function () { return {}; }) : {};
      }), ms, function () { if (ctl) ctl.abort(); });
  }
  return una(plazoMs).catch(function () {
    return new Promise(function (ok) { setTimeout(ok, pausaMs); }).then(function () { return una(plazo2Ms || plazoMs); });
  });
}
/* The agenda URL: the hold token keeps the grid showing THIS client the slot it took, and
   `prefer_medico` asks for one doctor's grid. */
export function slotsUrl(servicioId, holdToken, preferredMedico) {
  var query = [];
  if (holdToken) query.push("hold=" + encodeURIComponent(holdToken));
  if (preferredMedico) query.push("prefer_medico=" + encodeURIComponent(preferredMedico));
  return "/api/service-slots/" + encodeURIComponent(servicioId) +
    (query.length ? "?" + query.join("&") : "");
}
/* A grid is true until its earliest hour comes (`venceEn`, ms since epoch). */
export function grillaVencida(d, ahora) { return !!(d && d.venceEn && ahora >= d.venceEn); }
/* A refusal from the server that names the next free time keeps it apart: `proximo`
   {dia, hora, cuando}, `detalle_corto` without that sentence, `accion.url` the link that picks it. */
export function avisoDelServidor(j) {
  j = j || {};
  if (!j.proximo || !j.detalle_corto) return j.detalle || "";
  return { texto: j.detalle || "", corto: j.detalle_corto, proximo: j.proximo, url: (j.accion || {}).url || "" };
}
/* The `?slot=` of a query string, decoded; "" when absent or malformed. */
export function slotParam(search) {
  try {
    var m = /[?&]slot=([^&]+)/.exec(search);
    return m ? decodeURIComponent(m[1]) : "";
  } catch (e) { return ""; }
}
/* The `?animal=<id>` of a query string; "" when absent. */
export function animalParam(search) {
  return (/[?&]animal=(\d{1,12})(?:&|$)/.exec(search) || [])[1] || "";
}
/* «Mis turnos» from a receipt opens on that request's card. */
export function misTurnosHref(id) {
  var n = Number(id);
  return Number.isSafeInteger(n) && n > 0 ? "/my-requests?turno=" + n : "/my-requests";
}

/* ---------------------------------------------------------------- fechas */
/* A day as the wizard says it: the dates module's, else «dd/mm». `F`: dates.mjs or null. */
export function friendlyDia(F, iso) {
  if (F) { var d = (F.diaSemana || F.diaFechado)(iso); if (d) return d; }
  var p = String(iso || "").split("-");
  return p.length === 3 ? p[2] + "/" + p[1] : (iso || "");
}
/* A saved time as the wizard says it: the dates module's, else «YYYY-MM-DD HH:MM». */
export function slotGuardado(F, iso, hora) {
  if (F) { var d = F.larga(iso, hora); if (d) return d; }
  return String(iso || "") + (hora ? " " + hora : "");
}
/* The installation's wall time of a held turno: the approved time, else the one asked for, else the
   hold; null when none. */
export function paredDe(Dates, it) {
  if (!it || !Dates) return null;
  var p = null;
  if (it.turno_dt) p = Dates.paredInstalacion(it.turno_dt);
  if (!p && String(it.turno_pedido || "").length >= 16) p = Dates.paredInstalacion(it.turno_pedido);
  if (!p && it.hold && it.hold.dia && it.hold.hora) p = { dia: it.hold.dia, hora: it.hold.hora };
  return p;
}
export function cuandoDe(Dates, it) {
  var p = paredDe(Dates, it);
  return p ? (Dates.amigableSemana(p.dia, p.hora) || "") : "";
}
/* The notice over the grid for a time the person chose and lost. `when` is the time as said ("" when
   nothing was chosen); the server's own text wins. */
export function perdidoAviso(when, motivo, texto, T) {
  if (texto) return texto;
  if (motivo === "taken") {
    return when
      ? T("service.slots.notice_taken_when", { when: when }, "{when}: otra persona acaba de tomar ese turno. Elegí otro horario de ese día o de los siguientes.")
      : T("service.slots.notice_taken", null, "Ese horario lo acaba de tomar otra persona. Elegí otro.");
  }
  return when
    ? T("service.slots.notice_gone_when", { when: when }, "{when}: ese turno ya no está libre. Elegí otro horario de ese día o de los siguientes.")
    : T("service.slots.notice_gone", null, "El horario que habías elegido ya no está disponible. Elegí otro.");
}

/* ---------------------------------------------------------------- «Cambiar día» */
/* A held turno: approved, and it stays with its own doctor. */
export function cambioFijo(cambio) {
  return !!(cambio && cambio.estado === "aprobada" && cambio.mismo_profesional);
}
/* Is this person the doctor of the turno being moved? By id; a turno stored by name only compares
   names, as `_moved_to_doctor` does. */
export function esSuMedico(cambio, id, nombre) {
  if (!cambio) return false;
  return cambio.medico_asignado_id
    ? !!id && String(id) === String(cambio.medico_asignado_id)
    : mismaPersona(nombre, cambio.medico_asignado);
}
/* The id of the doctor a held turno stays with, "" when the turno is not held or nobody of the grid is
   that doctor. A row with the name only gets the id the grid gives that name. */
export function medicoFijoDelCambio(cambio, d) {
  if (!cambioFijo(cambio)) return "";
  if (cambio.medico_asignado_id) return String(cambio.medico_asignado_id);
  d = d || {};
  var gente = (d.medicos || []).map(function (m) { return { id: m.medico_id, nombre: m.medico }; })
    .concat(Array.isArray(d.profesionales) ? d.profesionales : [], d.profesional_unico ? [d.profesional_unico] : []);
  for (var i = 0; i < gente.length; i++) {
    if (gente[i] && gente[i].id && mismaPersona(gente[i].nombre, cambio.medico_asignado)) return String(gente[i].id);
  }
  return "";
}
/* The blocks of a grid «Cambiar día» offers. A held turno gets only the minutes its own doctor really
   holds: that doctor's named block, else the times of the unnamed grid that are theirs. A minute nobody
   is known to hold is not offered. */
export function bloquesDelCambio(cambio, d, respaldo) {
  var bloques = ((d && d.medicos) || []).slice();
  if (!cambioFijo(cambio)) return bloques;
  var suyo = medicoFijoDelCambio(cambio, d || respaldo);
  var propios = bloques.filter(function (m) {
    if (!m.medico_id && !m.medico) return false;
    return m.medico_id ? !!suyo && String(m.medico_id) === suyo : mismaPersona(m.medico, cambio.medico_asignado);
  });
  if (propios.length || !suyo) return propios;
  var unico = d.profesional_unico && d.profesional_unico.id ? String(d.profesional_unico.id) : "";
  var persona = (Array.isArray(d.profesionales) ? d.profesionales : [])
    .filter(function (p) { return String(p.id) === suyo; })[0];
  var horas = persona && Array.isArray(persona.horas) ? persona.horas : null;
  var out = [];
  bloques.forEach(function (m) {
    if (m.medico_id || m.medico) return;
    if (unico) { if (unico === suyo) out.push(m); return; }
    if (!horas) return;
    var turnos = (m.turnos || []).filter(function (t) { return horas.indexOf(t.dia + "T" + t.hora) !== -1; });
    if (!turnos.length) return;
    var suBloque = {};
    Object.keys(m).forEach(function (k) { suBloque[k] = m[k]; });
    suBloque.turnos = turnos;
    out.push(suBloque);
  });
  return out;
}
/* The people whose own hours hold the picked time (server `profesionales[].horas`); one without `horas`
   is taken to hold any. */
export function quienesTienenLaHora(profesionales, dia, hora) {
  var clave = dia + "T" + hora;
  return profesionales.filter(function (p) { return !Array.isArray(p.horas) || p.horas.indexOf(clave) !== -1; });
}
/* Who a confirmed turno will be with after the move, when that is not its own doctor: { nombre, id },
   { centro: true } when several hold the time and none is its own, null when it keeps its own. */
export function medicoNuevoDelCambio(cambio, wiz, profesionales) {
  if (!cambio || cambio.estado !== "aprobada" || !cambio.medico_asignado || cambioFijo(cambio)) return null;
  var h = wiz.holdMedico, u = wiz.slotUnico;
  var nuevo = wiz.slotMedico && wiz.slotMedicoId ? { nombre: wiz.slotMedico, id: wiz.slotMedicoId }
    : u && u.id && u.nombre ? { nombre: u.nombre, id: u.id }
    : h && h.id && wiz.slotDia === h.dia && wiz.slotHora === h.hora ? { nombre: h.nombre, id: h.id } : null;
  if (nuevo) return esSuMedico(cambio, nuevo.id, nuevo.nombre) ? null : nuevo;
  if (wiz.slotMedico || !wiz.slotDia || !wiz.slotHora) return null;
  var de = quienesTienenLaHora(profesionales, wiz.slotDia, wiz.slotHora);
  return de.length > 1 && !de.some(function (p) { return esSuMedico(cambio, p.id, p.nombre); }) ? { centro: true } : null;
}
/* Is the `?slot=` still free in the agenda? The turno's data or null. `bloques` are the blocks
   «Cambiar día» offers, `decir(dia, hora)` says a time. The same minute in a named block and in the
   shared one is that person's: the named block wins, wherever it sits. */
export function slotEnAgenda(bloques, want, decir) {
  var hallado = null;
  for (var i = 0; i < bloques.length; i++) {
    var m = bloques[i], ts = m.turnos || [];
    for (var j = 0; j < ts.length; j++) {
      if (ts[j].dia + "T" + ts[j].hora === want && (!hallado || (!hallado.medico && m.medico))) {
        var medico = m.medico || "";
        var cuando = decir(ts[j].dia, ts[j].hora);
        hallado = { preferencia: medico ? medico + " · " + cuando : cuando,
                    medico: medico, medico_id: m.medico_id || "",
                    cuando: cuando, dia: ts[j].dia, hora: ts[j].hora };
      }
    }
  }
  return hallado;
}
/* Who sees the patient at the chosen time — the ONE answer Confirmá and the receipt both give. */
export function profesionalDelTurno(wiz, respuesta) {
  var r = respuesta || {};
  if (r.estado === "aprobada") return r.medico_asignado || "";
  var unico = wiz.slotDia && !wiz.slotMedico ? wiz.slotUnico : null;
  var h = wiz.holdMedico;
  var porHold = h && !r.estado && wiz.slotDia === h.dia && wiz.slotHora === h.hora ? h.nombre : "";
  return wiz.slotMedico || r.medico_asignado || (unico && unico.nombre) || porHold || "";
}

/* ---------------------------------------------------------------- límite de turnos */
/* The turnos of the signed-in patient that count against the service's limit: this service, this DNI,
   pending or approved and not past. null when under the limit. `soloDigitos` is Format.digits. */
export function turnosAbiertosDe(respuesta, dni, servicioId, limite, soloDigitos) {
  var items = Array.isArray(respuesta) ? respuesta : ((respuesta && (respuesta.solicitudes || respuesta.items)) || []);
  if (!dni || !respuesta) return null;
  var mias = items.filter(function (it) {
    return it && String(it.servicio_id) === String(servicioId) && soloDigitos(it.paciente_dni || "") === dni &&
      (it.estado === "pendiente" || (it.estado === "aprobada" && it.turno_pasado !== true));
  });
  return mias.length >= limite ? { limite: limite, abiertas: mias } : null;
}
/* Where «Cambiar día» of the one held turno leads, or "" (several held, one imported from HSI, one past,
   one with no day yet). */
export function cambioDelLimite(info, servicioId) {
  var uno = info && info.abiertas && info.abiertas.length === 1 ? info.abiertas[0] : null;
  if (uno && uno.id != null && !uno.hsi_imported && uno.turno_pasado !== true &&
      (uno.turno_dt || uno.turno_pedido || (uno.hold && uno.hold.dia && uno.hold.hora))) {
    return "/service/" + encodeURIComponent(servicioId) + "/book?slots=1&change=" + encodeURIComponent(uno.id);
  }
  return "";
}
/* The time she just chose, as the held turno's move target. */
export function elegidoDelLimite(wiz) {
  if (!wiz.slotDia || !wiz.slotHora) return null;
  return { dia: wiz.slotDia, hora: wiz.slotHora, medico: String(wiz.slotMedico || "").trim(), medicoId: wiz.slotMedicoId || "" };
}
export function cambioAlElegido(cambio, el) {
  return cambio + "&slot=" + encodeURIComponent(el.dia + "T" + el.hora) + "&medico=" + encodeURIComponent(el.medicoId || "");
}
/* The sentence over the grid: how many turnos she holds and who attends. `cuando`: the held time as
   said ("" when unknown). */
export function limiteTexto(info, nombre, cuando, T) {
  var uno = info.abiertas.length === 1 ? info.abiertas[0] : null;
  var pedido = !!uno && !uno.turno_dt;
  var medico = uno ? String((pedido ? uno.medico_pedido : uno.medico_asignado) || "").trim() : "";
  return info.limite !== 1
    ? T("service.slots.limit_many", { servicio: nombre, n: info.limite }, "Ya tenés {n} turnos de {servicio}: es el máximo por persona.")
    : pedido && cuando
      ? (medico
        ? T("service.slots.limit_one_asked_doctor", { servicio: nombre, when: cuando, medico: medico },
            "Ya pediste un turno de {servicio}: {when}, con {medico}. Se puede tener uno por vez.")
        : T("service.slots.limit_one_asked", { servicio: nombre, when: cuando },
            "Ya pediste un turno de {servicio}: {when}. Se puede tener uno por vez."))
    : cuando && medico
      ? T("service.slots.limit_one_held_doctor", { servicio: nombre, when: cuando, medico: medico },
          "Ya tenés tu turno de {servicio}: {when}, con {medico}. Se puede tener uno por vez.")
      : cuando
        ? T("service.slots.limit_one_held", { servicio: nombre, when: cuando },
            "Ya tenés tu turno de {servicio}: {when}. Se puede tener uno por vez.")
        : T("service.slots.limit_one", { servicio: nombre }, "Ya tenés tu turno de {servicio}: se puede tener uno por vez.");
}
/* The main button's label on Confirmá: the time she chose is where the held turno moves. */
export function textoMoverAlElegido(Dates, el, T) {
  var dia = String(Dates.cortaFija(el.dia) || "").trim();
  var when = dia ? dia + ", " + el.hora : el.hora;
  return el.medico
    ? T("service.slots.limit_move_to_doctor", { when: when, medico: el.medico }, "Mover tu turno al {when} con {medico}")
    : T("service.slots.limit_move_to", { when: when }, "Mover tu turno al {when}");
}
/* The main button names the turno it moves: «Cambiar tu turno del lun 30 nov». */
export function textoCambioDelLimite(Dates, info, T) {
  var uno = info && info.abiertas && info.abiertas.length === 1 ? info.abiertas[0] : null;
  var p = paredDe(Dates, uno);
  var dia = p ? String(Dates.cortaFija(p.dia) || "").trim() : "";
  if (!dia) return T("service.slots.limit_change_day", null, "Cambiar día u hora");
  return T("service.slots.limit_change_held", { when: dia }, "Cambiar tu turno del {when}");
}

/* ---------------------------------------------------------------- grilla y calendario */
/* Where a time is: the specialty and the place, each linked when the server gave a page. `centro` is
   the page's own center ({slug, name}); the breadcrumb already names it, so the card repeats it only
   when the agenda is somewhere else. */
export function quienDonde(m, centro) {
  var partes = [];
  if (m.especialidad) {
    partes.push(m.esp_href
      ? '<a href="' + esc(m.esp_href) + '">' + esc(m.especialidad) + "</a>"
      : esc(m.especialidad));
  }
  var aqui = m.centro ? m.centro === (centro.slug || "") : (!!m.centro_nombre && m.centro_nombre === centro.name);
  if (aqui) {
    if (m.sede) partes.push(esc(m.sede));
  } else if (m.centro_nombre) {
    partes.push((m.centro_href
      ? '<a href="' + esc(m.centro_href) + '">' + esc(m.centro_nombre) + "</a>"
      : esc(m.centro_nombre)) + (m.sede ? ", " + esc(m.sede) : ""));
  } else if (m.sede) {
    partes.push(esc(m.sede));
  } else if (!partes.length && m.lugar) {
    partes.push(esc(m.lugar));
  }
  return partes.length
    ? '<div class="wz-medico-lugar">' + partes.join(", ") + "</div>"
    : "";
}
/* The greyed days the calendar draws: the explained ones the block does not offer. */
export function grisesDibujados(libres, grises) {
  return (grises || []).filter(function (g) {
    return g && g.dia && g.texto && libres.indexOf(g.dia) < 0;
  });
}
/* The days of one block's calendar: the free days green, each explained day with its reason. */
export function diasDelCalendario(libres, grises, T) {
  var CLASE_GRIS = { lleno: "medcal-lleno", abre: "medcal-abre" };
  var titulo = T("service.slots.available_title", null, "Hay turnos disponibles");
  var dias = libres.map(function (dia) { return { dia: dia, className: "medcal-libre", title: titulo }; });
  grisesDibujados(libres, grises).forEach(function (g) {
    dias.push({ dia: g.dia, className: CLASE_GRIS[g.estado] || "medcal-cerrado",
      title: g.texto, label: g.texto });
  });
  return dias;
}
/* What a touched greyed day says: its reason and, for a full day, the waitlist where the wizard
   offers it. `turnoDia`: the day of the turno being moved ("" on a new booking). */
export function diaGrisHtml(gris, turnoDia, T) {
  var texto = esc(gris.texto);
  var wl = "";
  if (gris.estado === "lleno") {
    if (!turnoDia) {
      var casilla = T("account.mine.requests.waitlist_toggle", null, "Avisame si se libera un turno antes");
      texto += " " + esc(T("service.slots.day_full_waitlist", { label: casilla },
        "Elegí otro día y, al terminar, marcá «{label}»."));
    } else if (gris.dia < turnoDia) {
      wl = '<div class="wz-calendar-wl" data-wl></div>';
    }
  }
  return "<p>" + texto + "</p>" + wl;
}

/* ---------------------------------------------------------------- cuenta y contacto */
/* The phone of the TURNO: the one typed in Confirmá, else the account's. */
export function telefonoDelTurno(wiz, u) {
  return wiz.contactoTurno == null ? String((u && u.contacto) || "") : wiz.contactoTurno;
}
/* Two phones are the same number: by the national form when both have one, else by their digits.
   `Format` is platform/format.mjs. */
export function mismoTelefono(Format, a, b) {
  var na = Format.telNacional(a), nb = Format.telNacional(b);
  return na && nb ? na === nb : normPhone(a) === normPhone(b);
}
export function ofreceGuardarTelefono(Format, wiz, u) {
  var turno = normPhone(telefonoDelTurno(wiz, u)), cuenta = normPhone((u && u.contacto) || "");
  return !!turno && !!cuenta && !mismoTelefono(Format, turno, cuenta);
}
/* The account's phone after Confirmá: the turno's only when the account had none, or the person ticked
   «Guardar también en mi cuenta» and the numbers differ. */
export function telefonoParaCuenta(Format, wiz, u, guardar) {
  var turno = normPhone(telefonoDelTurno(wiz, u)), cuenta = normPhone((u && u.contacto) || "");
  return (!cuenta || (guardar && ofreceGuardarTelefono(Format, wiz, u))) ? turno : cuenta;
}
/* What Confirmá sends to the account, or null when the step changes nothing of it. */
export function cuentaAActualizar(Format, wiz, u, nombre, apellido, email, guardarTel) {
  var contacto = telefonoParaCuenta(Format, wiz, u, guardarTel);
  var igual = contacto === normPhone((u && u.contacto) || "") &&
    email === String((u && u.email) || "").trim() &&
    nombre === String((u && u.nombre) || "").trim() &&
    apellido === String((u && u.apellido) || "").trim();
  if (igual) return null;
  return { nombre: nombre, apellido: apellido, nacimiento: u.nacimiento || "", sexo: u.sexo || "",
    contacto: contacto, email: email };
}
/* The patient of the turno: when it is the account holder, always the CURRENT account. Returns the
   patient and, as `.cambio`, whether the wizard must adopt `u` as its patient. */
export function pacienteDelTurno(wiz) {
  var p = wiz.paciente, u = wiz.usuario;
  var adopta = !!(p && u && p !== u && p.dni && String(p.dni) === String(u.dni));
  if (adopta) p = u;
  return { paciente: p || u || {}, adopta: adopta };
}

/* ---------------------------------------------------------------- animales */
/* The questions of the castration service, asked for the chosen animal: those whose species and sex
   lists (empty = any) include the animal's. */
export function preguntasDe(castracion, preguntas, a) {
  if (!castracion || !a) return [];
  return (preguntas || []).filter(function (q) {
    return (!q.especies || !q.especies.length || q.especies.indexOf(a.especie) >= 0) &&
      (!q.sexos || !q.sexos.length || q.sexos.indexOf(a.sexo) >= 0);
  });
}
/* The first required question without a valid answer, or null when all are answered. */
export function preguntaFaltante(qs, respuestas) {
  for (var i = 0; i < qs.length; i++) {
    var r = respuestas && respuestas[qs[i].id];
    if (qs[i].requerida !== false && (!r || (qs[i].opciones || []).indexOf(r) < 0)) return qs[i];
  }
  return null;
}
/* The saved animals the step offers: those that can still be booked for the service — its species when
   the catalog names one; castration: not neutered yet; no open booking of its own. */
export function animalesDelPaso(animales, servicioId, castra, especie) {
  return (animales || []).filter(function (a) {
    return (!especie || a.especie === especie) && !(castra && a.castrado) &&
      (a.servicios_abiertos || []).indexOf(servicioId) < 0;
  });
}
