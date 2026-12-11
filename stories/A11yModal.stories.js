// a11y.mjs: the keyboard layer every page shares. A window that says role="dialog" aria-modal="true"
// keeps Tab inside it; `focusables` lists the real stops and `wrapTarget` says where Tab goes from the
// last one. The story renders a window and prints the stops it computes.
import { focusables, wrapTarget } from "../static/platform/a11y.mjs";

export default {
  title: "Foundations/Keyboard layer",
  parameters: { layout: "padded" },
};

export const ModalStops = () => {
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  root.innerHTML =
    `<div role="dialog" aria-modal="true" aria-label="Cancelar turno" style="border:1px solid #888;border-radius:10px;padding:16px;max-width:360px;">` +
    `<p style="margin:0 0 12px;">¿Cancelar el turno del martes?</p>` +
    `<input aria-label="Motivo" style="width:100%;padding:8px;margin:0 0 12px;font:inherit;">` +
    `<button type="button" disabled>No disponible</button> ` +
    `<button type="button" data-modal-close>Volver</button> ` +
    `<button type="button">Cancelar turno</button></div>` +
    `<p data-report style="margin-top:12px;"></p>`;
  const dialog = root.querySelector('[role="dialog"]');
  // Stops need a layout to count as shown: wait until the story is attached.
  const report = () => {
    const stops = focusables(dialog);
    const last = stops[stops.length - 1];
    const next = wrapTarget(stops, last, false);
    root.querySelector("[data-report]").textContent =
      `${stops.length} paradas con Tab; desde la última, Tab va a: ${next ? (next.getAttribute("aria-label") || next.textContent) : "el navegador decide"}`;
  };
  new MutationObserver((_, obs) => { if (root.isConnected) { obs.disconnect(); report(); } })
    .observe(document.body, { childList: true, subtree: true });
  if (root.isConnected) report();
  return root;
};
