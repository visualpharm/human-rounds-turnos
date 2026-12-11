// change-history.mjs: «Historial de cambios» of a patient's data (who changed the name, birth date,
// sex, phone or email, when, and what it was before, with «Restaurar»). One component for the three
// places that show it; the host gives its helpers and the two URLs. Closed until asked.
import { create } from "../static/platform/change-history.mjs";

export default {
  title: "Admin queue/Change history",
  parameters: { layout: "padded" },
};

const ITEMS = [
  { id: 3, at: "2026-11-25T14:03:00-03:00", operator: "mesa1", field: "contacto", target: "patient", request_id: null, old: "2254 601234", new: "2254 605678", restores_id: null },
  { id: 2, at: "2026-11-24T09:40:00-03:00", operator: "mesa2", field: "nombre", target: "patient", request_id: null, old: "Ana", new: "Anna", restores_id: null },
];

function host(items) {
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  const ctx = {
    T: (key, vars, fallback) => fallback,
    esc,
    applyVars: (text, vars) => Object.keys(vars || {}).reduce((s, k) => s.split("{" + k + "}").join(String(vars[k])), text),
    fechaHora: (day, hm) => `${day.slice(8, 10)}/${day.slice(5, 7)} ${hm}`,
    errText: (body, fallback) => fallback,
    toast: () => {},
    alive: () => true,
    fetchJson: () => Promise.resolve({ res: { ok: true }, body: { items } }),
  };
  const urls = { list: "/story/history", restore: (id) => "/story/history/" + id + "/restore" };
  const history = create(ctx);
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  root.innerHTML = history.boxHtml();
  root.addEventListener("click", (event) => history.click(event, urls));
  return { root, history };
}

export const Closed = () => host(ITEMS).root;

export const Open = () => {
  const { root, history } = host(ITEMS);
  history.load(root.querySelector("[data-hist-box]"), { list: "/story/history" });
  return root;
};

export const Empty = () => {
  const { root, history } = host([]);
  history.load(root.querySelector("[data-hist-box]"), { list: "/story/history" });
  return root;
};
