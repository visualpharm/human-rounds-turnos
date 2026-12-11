// Three small staff-panel pieces: the «Pendientes» strip at the top of Solicitudes
// (admin-pendientes.mjs), the «Ayuda» window (admin-help.mjs) and the «Tu opinión» form
// (admin-opinion.mjs), plus the support chat button (support-chat.mjs). The real modules draw
// and answer; the only stand-in is a local fetch, restored after each story.
import { refresh as refreshPendientes } from "../static/platform/admin-pendientes.mjs";
import * as Help from "../static/platform/admin-help.mjs";
import * as Opinion from "../static/platform/admin-opinion.mjs";
import * as SupportChat from "../static/platform/support-chat.mjs";

export default {
  title: "Admin content/Staff widgets",
  parameters: { layout: "padded" },
  beforeEach: () => {
    const previous = window.fetch;
    const disposers = [];
    window.__StaffWidgets = { disposers };
    return () => {
      disposers.forEach((dispose) => { try { dispose(); } catch (_) { /* already gone */ } });
      window.fetch = previous;
      delete window.__StaffWidgets;
    };
  },
};

const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), {
  status, headers: { "Content-Type": "application/json" },
}));
const pathOf = (input) => new URL(input instanceof Request ? input.url : input, window.location.href).pathname;

export const PendingStrip = () => {
  window.fetch = (input) => (pathOf(input) === "/api/admin/requests/group-reschedule"
    ? reply({
      total: 2, sin_lugar: 0,
      turnos: [
        { paciente: "Ana Prueba", medico: "Dra. Sosa", medico_id: "sosa", servicio: "Clinica medica", centro: "Hospital", dia: "2026-12-02", hora: "09:00" },
        { paciente: "Luis Ensayo", medico: "Dr. Vega", medico_id: "vega", servicio: "Pediatria", centro: "CAPS Norte", dia: "2026-12-03", hora: "10:30" },
      ],
    })
    : reply({}, 404));
  const root = document.createElement("section");
  root.innerHTML = '<div id="sol-pendientes"></div><ul id="sol-pendientes-list" hidden style="margin:0;"></ul>';
  requestAnimationFrame(() => refreshPendientes(true));
  return root;
};

export const HelpWindow = () => {
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  root.innerHTML =
    '<button type="button" class="btn" data-help-open aria-expanded="false">Ayuda</button>' +
    '<section data-help hidden tabindex="-1" style="margin-top:12px;max-width:360px;border:1px solid #888;border-radius:10px;padding:16px;">' +
    '<h2 style="margin:0 0 8px;font-size:18px;">Consejos de uso</h2><p style="margin:0 0 12px;">Buscá un paciente por apellido o DNI.</p>' +
    '<button type="button" class="btn" data-help-close>Cerrar</button></section>';
  requestAnimationFrame(() => Help.mount(root.querySelector("[data-help-open]"), root.querySelector("[data-help]")));
  return root;
};

export const OpinionForm = () => {
  window.fetch = (input) => (pathOf(input) === "/api/admin/opinion" ? reply({ ok: true }) : reply({}, 404));
  const root = document.createElement("section");
  root.style.maxWidth = "520px";
  root.innerHTML = '<p id="opinion-status" role="status" hidden></p><div id="opinion-host"></div>';
  requestAnimationFrame(() => {
    const handle = Opinion.mount(root.querySelector("#opinion-host"));
    window.__StaffWidgets?.disposers.push(() => handle.destroy());
  });
  return root;
};

export const SupportChatButton = () => {
  window.fetch = (input) => (pathOf(input) === "/api/admin/support-chat" ? reply({ enabled: false }) : reply({}, 404));
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "btn";
  button.textContent = "Escribir a soporte";
  button.setAttribute("data-support-chat", "");
  const screen = document.createElement("p");
  screen.textContent = "Pantalla: " + SupportChat.screenOf("/admin/solicitudes");
  root.append(button, screen);
  requestAnimationFrame(() => SupportChat.mount(button));
  return root;
};
