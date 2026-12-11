// The one loader every late-arriving screen boots through: the REAL
// static/platform/screen-boot.mjs `bootScreen()` over a host, a recovery
// <template> and a controller that answers, answers late or fails. The
// <template> copies below carry the same text as templates/_screen_load_late.html and the
// screens' own recovery copy; the behavior on show (the eight-second deadline
// only says the load is late, a real failure stops it) is the module's.
import { bootScreen, SLOW_AFTER_MS } from "../static/platform/screen-boot.mjs";
import "../static/root/admin-direct.css";

export default {
  title: "Admin/Screen boot",
  parameters: { layout: "padded" },
};

let seq = 0;

function stage(title) {
  const id = "sb" + (++seq);
  const wrap = document.createElement("div");
  wrap.style.cssText = "max-width:640px;font:16px/1.4 system-ui;";
  wrap.innerHTML =
    "<h3>" + title + "</h3>"
    + '<div id="' + id + '-host" style="min-height:96px;border:1px dashed #999;padding:12px;">Cargando…</div>'
    + '<template id="' + id + '-recovery"><p role="alert">No se pudo cargar la pantalla. '
    + '<button type="button" class="btn" data-retry>Recargar</button></p></template>'
    + '<template id="' + id + '-late"><span class="screen-load-late-text" role="status">'
    + 'La carga tarda más de lo normal.</span> <button type="button" class="btn" data-retry>Recargar</button></template>';
  return { id, wrap, host: wrap.querySelector("#" + id + "-host") };
}

function boot(title, load, mount) {
  const s = stage(title);
  // The host is in the page once the story is attached; boot on the next frame.
  requestAnimationFrame(() => {
    bootScreen({ host: s.host, recovery: s.id + "-recovery", late: s.id + "-late", load, mount });
  });
  return s.wrap;
}

function controller(host, ms) {
  return {
    ready: new Promise((resolve) => setTimeout(() => {
      host.textContent = "La pantalla ya está lista.";
      resolve();
    }, ms)),
    destroy() {},
  };
}

export const Ready = () => {
  const s = stage("The controller arrives at once");
  requestAnimationFrame(() => {
    bootScreen({
      host: s.host, recovery: s.id + "-recovery", late: s.id + "-late",
      load: () => Promise.resolve({}),
      mount: () => controller(s.host, 0),
    });
  });
  return s.wrap;
};

// The deadline: after SLOW_AFTER_MS (eight seconds) the late copy appears beside
// the screen and the load goes on; the controller answers later and the copy goes.
export const Late = () => {
  const s = stage("The controller answers after " + (SLOW_AFTER_MS / 1000 + 4) + " seconds");
  requestAnimationFrame(() => {
    bootScreen({
      host: s.host, recovery: s.id + "-recovery", late: s.id + "-late",
      load: () => Promise.resolve({}),
      mount: () => controller(s.host, SLOW_AFTER_MS + 4000),
    });
  });
  return s.wrap;
};

// A real failure stops the load and shows the screen's own recovery copy.
export const Failed = () => boot(
  "The controller fails to load",
  () => Promise.reject(new Error("boom")),
  () => ({ ready: Promise.resolve() }),
);
