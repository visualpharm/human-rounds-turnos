// animal-breeds.mjs: the local list of breeds a person can pick while typing an animal's breed
// (Zoonosis). The field stays free text; the list only suggests. «Mestizo» leads each list.
import { breeds, breedOptionsHtml } from "../static/platform/animal-breeds.mjs";

export default {
  title: "Zoonosis/Animal breeds",
  parameters: { layout: "padded" },
};

function field(species, label) {
  const root = document.createElement("div");
  root.style.font = "16px/1.4 system-ui, sans-serif";
  root.style.maxWidth = "360px";
  const listId = "breeds-" + (species || "all");
  root.innerHTML =
    `<label for="in-${listId}" style="display:block;margin:0 0 6px;font-weight:600;">${label}</label>` +
    `<input id="in-${listId}" list="${listId}" placeholder="Raza" style="width:100%;padding:10px;font:inherit;">` +
    `<datalist id="${listId}">${breedOptionsHtml(species)}</datalist>` +
    `<p style="margin:8px 0 0;">${breeds(species).length} razas sugeridas</p>`;
  return root;
}

export const Dogs = () => field("perro", "Raza del perro");
export const Cats = () => field("gato", "Raza del gato");
export const AnyOther = () => field("", "Raza");
