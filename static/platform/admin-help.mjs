// admin-help.mjs — the panel's «Ayuda» window (templates/admin/base.html,
// staff round 5 H2). «Ayuda» opens the «Consejos de uso» first and, where
// the installation has the support chat, «Escribir a soporte» after them
// (support-chat.mjs owns that button).
//
// - Beside the screen, never over it: no backdrop, no focus trap, so the
//   screen behind stays usable while the window is open and while the chat
//   loads.
// - Opening moves focus to the window; Escape, «Cerrar» or «Ayuda» again
//   closes it and gives focus back to «Ayuda».
// - The chat opening closes the window (support-chat.mjs fires `help:close`
//   on its button), so the two never stack.

//
// «Tu opinión» (2026-11-29) is a second window of the same kind beside it:
// its own floating button, the staff's one form (admin-opinion.mjs) inside,
// loaded on the first press. One window at a time: opening one closes the other.

export function mount(opener, panel, { onOpen } = {}) {
  if (!opener || !panel) return null;
  const isOpen = () => !panel.hidden;
  const open = () => {
    panel.hidden = false;
    opener.setAttribute("aria-expanded", "true");
    panel.focus();
    if (onOpen) onOpen();
  };
  const close = (refocus) => {
    if (!isOpen()) return;
    const inside = panel.contains(document.activeElement);
    panel.hidden = true;
    opener.setAttribute("aria-expanded", "false");
    if (refocus || inside) opener.focus();
  };
  opener.addEventListener("click", () => (isOpen() ? close(true) : open()));
  const closer = panel.querySelector("[data-help-close]");
  if (closer) closer.addEventListener("click", () => close(true));
  panel.addEventListener("help:close", () => close(false));
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || !isOpen()) return;
    if (!panel.contains(document.activeElement) && document.activeElement !== opener) return;
    e.preventDefault();
    close(true);
  });
  return { open, close, isOpen };
}

// The «Tu opinión» window: the form arrives on the first press and takes the
// focus; the screen it reports is the one behind it, and the picture leaves
// out the floating buttons and windows themselves.
export function mountFeedback(opener, panel, { onOpen, load = (url) => import(url), where = () => location.pathname + location.search } = {}) {
  if (!opener || !panel) return null;
  const host = panel.querySelector("[data-feedback-form]");
  const status = panel.querySelector("[data-feedback-status]");
  let form = null;
  const screenshot = async () => (await load(panel.dataset.shot)).capture({ exclude: [".adm-float", ".adm-help"] });
  const start = () => {
    if (onOpen) onOpen();
    // Every opening starts with the picture ticked, whatever was left unticked last time.
    if (form) { form.then((f) => { if (!f) return; if (f.reopen) f.reopen(); if (api.isOpen()) f.focus(); }); return; }
    form = load(panel.dataset.form)
      .then((mod) => { status.textContent = ""; status.hidden = true; const f = mod.mount(host, { status, page: where, screenshot }); if (api.isOpen()) f.focus(); return f; })
      .catch(() => { form = null; status.textContent = panel.dataset.failed; status.hidden = false; return null; });
  };
  const api = mount(opener, panel, { onOpen: start });
  return api;
}

if (typeof document !== "undefined" && document.querySelector) {
  const windows = {};
  windows.help = mount(document.querySelector("[data-help-open]"), document.querySelector("[data-help]"),
    { onOpen: () => windows.feedback && windows.feedback.close(false) });
  windows.feedback = mountFeedback(document.querySelector("[data-feedback-open]"), document.querySelector("[data-feedback]"),
    { onOpen: () => windows.help && windows.help.close(false) });
}
