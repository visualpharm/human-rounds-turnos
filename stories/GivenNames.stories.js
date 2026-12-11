// given-names.mjs: the sex a form fills in by itself from the given names (RENAPER dictionary);
// the surname never decides, an unrecognised name answers nothing and the form asks as before.
import { sexFor } from "../static/platform/given-names.mjs";

export default {
  title: "Foundations/Given names",
  parameters: { layout: "padded" },
};

const SAMPLES = ["Lucía", "Martín Ezequiel", "María de los Ángeles", "Alex", "Xzqv"];
const LABEL = { F: "Femenino", M: "Masculino", "": "Sin sugerencia" };

export const SexFromTheName = () => {
  const root = document.createElement("div");
  root.style.font = "16px/1.5 system-ui, sans-serif";
  root.innerHTML =
    `<table style="border-collapse:collapse;"><thead><tr>` +
    `<th style="text-align:left;padding:6px 16px 6px 0;">Nombres</th><th style="text-align:left;padding:6px 0;">Sexo sugerido</th></tr></thead><tbody>` +
    SAMPLES.map((n) =>
      `<tr><td style="padding:6px 16px 6px 0;">${n}</td><td style="padding:6px 0;">${LABEL[sexFor(n)]}</td></tr>`
    ).join("") +
    `</tbody></table>`;
  return root;
};
