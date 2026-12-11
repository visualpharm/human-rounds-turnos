// admin-jobs.mjs is how a panel action that ran as a background job waits for its answer: the server
// says «trabajando» with a reading id, the screen asks /api/admin/trabajos/<id> until the action's own
// answer arrives, or gives up past the ceiling. The stories call the REAL esperarTrabajo; only the
// screen's api() is replaced by a canned queue of answers, so each story shows one outcome as a log.
import { esperarTrabajo } from "../static/platform/admin-jobs.mjs";

export default {
  title: "Panel/Background job wait",
  parameters: { layout: "padded" },
};

function log(title, note) {
  const root = document.createElement("div");
  root.style.font = "14px/1.5 system-ui, sans-serif";
  root.style.color = "var(--text)";
  root.innerHTML =
    `<h3 style="margin:0 0 4px;font-size:16px;">${title}</h3>` +
    `<p style="margin:0 0 14px;color:var(--text-3);font-size:13px;max-width:62ch;">${note}</p>` +
    `<ol style="margin:0;padding-left:20px;font-family:ui-monospace,monospace;font-size:12.5px;"></ol>`;
  return { root, add: (text) => root.querySelector("ol").insertAdjacentHTML("beforeend", `<li>${text}</li>`) };
}

function run(title, note, answers, options) {
  const { root, add } = log(title, note);
  const queue = answers.slice();
  const pedir = async (url) => {
    add(`GET ${url}`);
    const next = queue.shift();
    if (next instanceof Error) throw next;
    return next;
  };
  esperarTrabajo({ estado: "trabajando", lectura: "job-1" }, pedir, { cada: 400, ...options })
    .then((out) => add(`<b>answer:</b> ${JSON.stringify(out)}`))
    .catch((err) => add(`<b>error:</b> ${err.message}`));
  return root;
}

export const WorkingThenDone = () =>
  run("Working, working, done",
    "The screen asks again while the job works and ends with the action's own answer.",
    [{ estado: "trabajando" }, { estado: "trabajando" }, { ok: true, item: { clave: "x" } }]);

export const TheJobFailed = () =>
  run("The job's own error",
    "An error status from the job reaches the screen the way the action's own error did.",
    [{ estado: "trabajando" }, new Error("El proveedor no responde.")]);

export const PastTheCeiling = () =>
  run("Past the ceiling",
    "A job that never finishes ends with the screen's own text, not a spinner that never stops.",
    Array.from({ length: 20 }, () => ({ estado: "trabajando" })),
    { tope: 1500, mensaje: "La tarea sigue en curso. Volvé a mirar en unos minutos." });
