// The closing wizard as the desk sees it after «Cerrar días»: what is closed, the turnos already
// distributed, the conflicts solved in their rows, the outcome. Real render functions of
// static/platform/admin-close-wizard.mjs with its own styles; the catalog's Spanish fallbacks.
import * as Wizard from "../static/platform/admin-close-wizard.mjs";
import "../static/root/admin-direct.css";

export default {
  title: "Admin/Close wizard",
  parameters: { layout: "padded" },
};

const slot = (dia, hora, extra) => Object.assign({ servicio_id: "cardiologia", servicio: "Cardiología", centro: "Hospital",
  medico: "Ana Ruiz", dia, hora }, extra || {});
const turno = (id, paciente, hora, extra) => Object.assign({ id, paciente, servicio: "Cardiología", medico: "Ana Ruiz",
  centro: "Hospital", dia: "2026-12-01", hora, en_hsi: false, nuevo: null, opciones: [], conflicto: null }, extra || {});

const CAPS = [slot("2026-12-03", "10:00", { centro: "CAPS Norte", medico: "Luis Paz" }),
  slot("2026-12-04", "10:20", { centro: "CAPS Norte", medico: "Luis Paz" })];
const PROP = { total: 5, turnos: [
  turno("a1", "Juan Pérez", "09:00", { nuevo: slot("2026-12-02", "09:00"), opciones: [slot("2026-12-02", "09:00")] }),
  turno("a2", "Marta Gómez", "09:20", { nuevo: slot("2026-12-02", "09:20"), opciones: [slot("2026-12-02", "09:20")] }),
  turno("a3", "Rosa Díaz", "09:40", { nuevo: slot("2026-12-02", "10:00", { medico: "Luis Paz" }),
    opciones: [slot("2026-12-02", "10:00", { medico: "Luis Paz" })] }),
  turno("b1", "Carlos Sosa", "10:00", { nuevo: CAPS[0], opciones: CAPS, conflicto: "otro_centro" }),
  turno("c1", "Elena Ríos", "10:20", { conflicto: "sin_lugar", en_hsi: true }),
] };

function frame(step, body, opts) {
  const box = document.createElement("div");
  box.className = "cw-dialog";
  box.style.cssText = "position:static;display:block;margin:0;";
  box.innerHTML = "<style>" + Wizard.css + "</style>"
    + '<div class="cw-head"><h2 class="cw-title">' + Wizard.titleOf(step, PROP, opts) + "</h2>"
    + '<button type="button" class="cw-x hr-x" aria-label="Cerrar ventana"></button></div>'
    + '<div class="cw-body">' + body + "</div>";
  return box;
}

export const Closing = () => frame("cierre", Wizard.cierreHtml({ modo: "dia", desde: "2026-12-01", motivo: "enfermedad" },
  { variosCentros: true }), { nombre: "Ana Ruiz" });

export const Distribution = () => frame("lista", Wizard.listaHtml(PROP));

// No conflicts: the channels, who to call, the folded message and the «WhatsApp not connected» line
// right above the one button.
const NOTIFIED = { total: 3, turnos: [
  turno("a1", "Juan Pérez", "09:00", { nuevo: slot("2026-12-02", "09:00"), avisos: ["email"] }),
  turno("a2", "Marta Gómez", "09:20", { nuevo: slot("2026-12-02", "09:20", { medico: "Luis Paz" }), avisos: ["email", "whatsapp"] }),
  turno("a3", "Rosa Díaz", "09:40", { nuevo: slot("2026-12-02", "09:40"), avisos: [], telefono: "2254 51-1234" }),
  turno("a4", "Elena Ríos", "10:00", { nuevo: slot("2026-12-02", "10:00"), avisos: [], dni: "30111222" }),
], muestras: [{ id: "a1", accion: "mover", servicio_id: slot("2026-12-02", "09:00").servicio_id, medico: slot("2026-12-02", "09:00").medico,
  dia: "2026-12-02", hora: "09:00", paciente: "Juan Pérez", antes: "martes 1 de diciembre, 09:00", despues: "miércoles 2 de diciembre, 09:00",
  subject: "Tu turno de Cardiología cambió de día", text: "Hola Juan,\n\nTu turno de Cardiología con Ana Ruiz pasó al miércoles 2 de diciembre, 09:00, en Hospital.\n\nSi no podés venir, cancelalo desde tu cuenta.",
  whatsapp: "Tu turno de Cardiología pasó al miércoles 2 de diciembre, 09:00." }] };

export const DistributionWithNotice = () => {
  const box = frame("lista", Wizard.listaHtml(NOTIFIED));
  const wa = '<p class="adm-wa-notice" role="note">Los avisos por WhatsApp no funcionan: el administrador tiene que conectar un número de WhatsApp. <a href="#">Conectar WhatsApp</a></p>';
  // The shell's line (window.sanaWaNotice) is not on a story page: it goes where the wizard puts it.
  box.querySelector(".cw-body").innerHTML = Wizard.listaHtml(NOTIFIED)
    .replace('<details class="cw-sample"', wa + '<details open class="cw-sample"');
  return box;
};

export const Conflicts = () => frame("conflictos", Wizard.conflictosHtml(PROP, Wizard.defaultChoices(PROP)));

// The last step: by which channel the notice went, and the patients nobody reached, to call.
export const Outcome = () => {
  const prop = { turnos: NOTIFIED.turnos };
  const done = { movidos: prop.turnos.length, cancelados: 0, dejados: 0,
    resultados: prop.turnos.map((t) => ({ id: t.id, estado: "movido" })) };
  return frame("resultado", Wizard.resultadoHtml(done, 1, prop, {}));
};
