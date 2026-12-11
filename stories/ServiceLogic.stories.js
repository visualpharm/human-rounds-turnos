// service-logic.mjs: the pure logic of the booking wizard (no DOM). The story calls the real
// functions and prints what they return: how seconds read in words and what the hold notice says.
import { holdAvisoTexto, AVISO_SEG } from "../app/modules/turnos/service-logic.mjs";

export default {
  title: "Foundations/Booking wizard logic",
  parameters: { layout: "padded" },
};

export const HoldNotice = () => {
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  const T = (key, vars, fallback) =>
    fallback.replace(/\{(\w+)\}/g, (m, k) => (vars && vars[k] != null ? vars[k] : m));
  const rows = [AVISO_SEG + 30, AVISO_SEG, 45, 12, 0].map((left) => {
    const text = holdAvisoTexto(left, T) || "(sin aviso)";
    return `<li>${left} s restantes: ${text}</li>`;
  });
  root.innerHTML = `<ul style="margin:0;padding-left:20px;">${rows.join("")}</ul>`;
  return root;
};
