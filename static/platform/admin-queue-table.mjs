// admin-queue-table.mjs — the day queue's table, as the shared width engine
// (admin-table.mjs) sees it: which columns give way, in which order they drop
// and what a cell asks for. ONE description for two moments (2026-11-16):
//  - the first paint: cola.html boots the engine on the server's table, so
//    the columns already have the width the controller will give them;
//  - the controller (admin-queue.mjs) takes the table over when it mounts and
//    creates its own instance from the same config.
// Before this the server table sat in the browser's auto layout and the list
// jumped when the controller answered (64 px at 1440, 76 pt at 390).

export const LS_COLS = "st_cola_cols";

// min / max / flex / entero per column key (admin-queue.mjs COLS_ALL carries
// the labels and the gear; the widths live here).
export const WIDTHS = Object.freeze({
  // The row's checkbox (2026-11-29).
  sel: Object.freeze({ min: 38, repite: true }),
  hora: Object.freeze({ min: 62 }),
  // `entero`: el nombre con la edad se lee entero; antes de recortarlo cae
  // una columna vacía o de DROP (responsable del producto, 2026-11-04).
  paciente: Object.freeze({ min: 150, max: 360, flex: 1, entero: 2 }),
  // A name column has no width cap.
  medico: Object.freeze({ min: 140, flex: 1, entero: 2 }),
  // A fixed width: the free width is the summary's; a longer name clips with its title.
  servicio: Object.freeze({ min: 150 }),
  confirmo: Object.freeze({ min: 78 }),
  solicitado: Object.freeze({ min: 104 }),
  cobertura: Object.freeze({ min: 110, max: 260, flex: 1 }),
  // The doctor's day (2026-11-28): each part of the interview is a column.
  // `repite`: a triage or an arrival every row shares stays in its column,
  // never lifted above the table as a «common» value. The summary takes what
  // is left and clips in one line.
  triaje: Object.freeze({ min: 92, repite: true }),
  resumen: Object.freeze({ min: 180, flex: 3, repite: true }),
  // As narrow as its three bars (2026-11-29).
  asistencia: Object.freeze({ min: 44, max: 44, repite: true }),
  // The arrival and the visit's button, one cell (2026-11-29).
  llegada: Object.freeze({ min: 150, repite: true }),
  relleno: Object.freeze({ min: 0, relleno: true }),
});

// Columnas que pueden caerse (en este orden) cuando el ancho no alcanza: las
// que eligió la persona en el engranaje ceden antes que el nombre y el
// médico. Lo que cae sigue estando a un click, en la ficha.
export const DROP = Object.freeze(["solicitado", "cobertura", "servicio", "confirmo"]);

export function hostCola() { return document.getElementById("cola-results"); }

// Una columna cuyas celdas de turno son todas «—» (.queue-td-empty) no dice
// nada: si falta ancho, es la primera en caer.
export function columnaVacia(k) {
  const h = hostCola();
  if (!h) return false;
  const tds = h.querySelectorAll('table.queue-table tr[data-cola-row] > td[data-col="' + k + '"]');
  if (!tds.length) return false;
  for (let i = 0; i < tds.length; i++) {
    if (!tds[i].classList.contains("queue-td-empty")) return false;
  }
  return true;
}

// Lo que pide el texto de cada celda de una columna (nombre con edad,
// servicio), medido mientras la tabla se mide sin recortar. El botón de la
// extensión HSI no cuenta como texto: su lugar es el relleno derecho.
export function anchosCelda(k) {
  const h = hostCola();
  if (!h || typeof document.createRange !== "function") return null;
  const r = document.createRange();
  const out = [];
  h.querySelectorAll('table.queue-table tr[data-cola-row] > td[data-col="' + k + '"]').forEach(function (td) {
    const hsi = td.querySelector(".hr-hsi");
    r.selectNodeContents(td);
    if (hsi && hsi.parentNode === td) r.setEndBefore(hsi);
    const st = getComputedStyle(td);
    const w = r.getBoundingClientRect().width + (parseFloat(st.paddingLeft) || 0) + (parseFloat(st.paddingRight) || 0);
    out.push(Math.min(Math.ceil(w), Math.ceil(td.getBoundingClientRect().width)));
  });
  return out;
}

function phone() {
  try { return window.matchMedia("(max-width:640px)").matches; } catch (e) { return false; }
}

// The engine config both moments share; `over` brings what only the
// controller knows (its live column list, the chosen columns, the stacking
// rule of its own breakpoints).
export function engineConfig(over) {
  return Object.assign({
    clave: "cola",
    almacen: LS_COLS,                 // conserva los anchos ya elegidos
    selector: "table.queue-table",
    host: hostCola,
    medirClase: "queue-measuring",
    tablas: function () {
      const h = hostCola();
      return h ? h.querySelectorAll("table.queue-table") : [];
    },
    // El bloque de la tabla de turnos, no el primero de #cola-results: con un
    // médico elegido, el primero es la cabecera del médico.
    medio: function () {
      const h = hostCola();
      const tb = h && h.querySelector("table.queue-table");
      return tb ? tb.closest(".cnt-table-wrap") : null;
    },
    drop: DROP.slice(),
    vacia: columnaVacia,
    anchosCelda: anchosCelda,
    fill: false,
    dropClase: function (k) { return "queue-hide-" + k; },
    apilado: function () {
      return phone() || window.matchMedia("(max-width:1024px)").matches;
    },
  }, over || {});
}

let boot = null;
let taken = false;   // the controller got there first: no boot instance

// The server's table, fitted before the controller arrives. Columns come from
// its <colgroup>; a column the person switched on in the gear is "chosen"
// (shown even when empty), as the controller decides (data-cola-chosen).
export function bootFit(Table) {
  const h = hostCola();
  const tb = h && h.querySelector("table.queue-table");
  if (!Table || !tb || boot || taken) return null;
  const cols = Array.prototype.map.call(tb.querySelectorAll("colgroup col[data-col]"), function (col) {
    const key = col.getAttribute("data-col");
    return Object.assign({ key: key }, WIDTHS[key] || { min: 0 });
  });
  const chosen = String(tb.getAttribute("data-cola-chosen") || "").split(" ").filter(Boolean);
  boot = Table.crear(engineConfig({
    cols: function () { return cols; },
    elegida: function (k) { return chosen.indexOf(k) !== -1; },
  }));
  boot.autoFit();
  return boot;
}

// The controller owns the table from here: the boot instance lets go of the
// selector (its inline widths stay until the controller refits, same frame).
export function takeOver() {
  if (boot) boot.dispose();
  boot = null;
  taken = true;
}
