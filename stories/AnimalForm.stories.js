// static/platform/animal-form.mjs draws the animal's form, the same one the
// booking wizard and «Mis animales» show. This story calls its real
// formHtml()/wire()/injectStyle() on the shared choice tiles.
import * as AnimalForm from "../static/platform/animal-form.mjs";
import * as Tiles from "../static/platform/choice-tiles.mjs";
import { t } from "../static/platform/i18n.mjs";

export default {
  title: "Public site/Formulario del animal",
  parameters: { layout: "padded" },
};

function form(animal) {
  AnimalForm.injectStyle(document);
  const host = document.createElement("div");
  host.innerHTML = AnimalForm.formHtml({ prefix: "st", T: t, Tiles, animal });
  AnimalForm.wire(host, "st", { Tiles });
  return host;
}

export const Nuevo = () => form(null);
export const Cargado = () =>
  form({ especie: "perro", nombre: "Toby", sexo: "macho", peso_kg: 12 });
