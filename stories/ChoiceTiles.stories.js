import { tilesHtml, unitRowHtml, wireUnitRow, injectStyle } from "../static/platform/choice-tiles.mjs";

export default {
  title: "Public site/Choice tiles",
  parameters: { layout: "padded" },
};

function mount(html, after) {
  injectStyle(document);
  const host = document.createElement("div");
  host.style.maxWidth = "520px";
  host.innerHTML = html;
  if (after) after(host);
  return host;
}

export const Relationship = {
  render: () => mount(tilesHtml({ name: "story-rel", label: "Who is it", value: "nieto", options: [
    { value: "hijo", label: "Hijo/a", icon: "family-sf-regular.svg" },
    { value: "nieto", label: "Nieto/a", icon: "baby-sf-regular.svg" },
    { value: "sobrino", label: "Sobrino/a", icon: "boy-sf-regular.svg" },
    { value: "madre", label: "Madre", icon: "standing-woman-sf-regular.svg" },
    { value: "padre", label: "Padre", icon: "standing-man-sf-regular.svg" },
    { value: "abuelo", label: "Abuelo/a", icon: "elderly-person-sf-regular.svg" },
  ] })),
};

export const TextOnly = {
  render: () => mount(tilesHtml({ name: "story-sex", label: "Sexo", options: [
    { value: "F", label: "Femenino" }, { value: "M", label: "Masculino" }, { value: "X", label: "Otro" },
  ] })),
};

export const Large = {
  render: () => mount(tilesHtml({ name: "story-big", size: "lg", options: [
    { value: "a", label: "Hijo/a", icon: "family-sf-regular.svg" },
    { value: "b", label: "Pareja", icon: "couple-sf-regular.svg" },
  ] })),
};

export const UnitRow = {
  render: () => mount(unitRowHtml({ id: "story-peso", label: "Peso", unit: "kg", maxlength: 2, unknownLabel: "No sé" }),
    (host) => wireUnitRow(host, "story-peso")),
};
