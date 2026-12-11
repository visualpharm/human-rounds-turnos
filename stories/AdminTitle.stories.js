// static/platform/admin-title.mjs owns the markup of the admin title's group
// heading. This story calls its real groupHtml(), never copied markup.
import * as Title from "../static/platform/admin-title.mjs";
import "../static/root/admin-direct.css";

export default {
  title: "Admin/Título y grupo",
  parameters: { layout: "padded" },
};

export const Grupo = () => {
  const h = document.createElement("div");
  h.innerHTML =
    Title.groupHtml({ text: "Horarios de hoy" })
    + Title.groupHtml({ text: "Con un estado", level: 3, action: "<span>3 turnos</span>" });
  return h;
};
