/* animal-breeds.mjs — the breeds a person can pick while typing an animal's breed (Zoonosis).
   A local list in Spanish, no outside service: the field stays free text, this only suggests.
   «Mestizo» leads each list (most animals at a municipal center are mixed). */

export var DOG_BREEDS = [
  "Mestizo", "Caniche", "Labrador", "Golden retriever", "Ovejero alemán", "Pastor belga", "Border collie",
  "Bulldog francés", "Bulldog inglés", "Bulldog americano", "Boxer", "Dogo argentino", "Doberman",
  "Rottweiler", "Pitbull", "Staffordshire bull terrier", "Schnauzer", "Yorkshire terrier", "Chihuahua",
  "Pug", "Shih tzu", "Dachshund (salchicha)", "Beagle", "Cocker spaniel", "Fox terrier", "Jack Russell terrier",
  "Pomerania", "Maltés", "Bichón frisé", "Siberian husky", "Alaskan malamute", "Akita", "Cimarrón uruguayo",
  "Galgo", "Gran danés", "San Bernardo", "Mastín", "Collie", "Setter irlandés", "Weimaraner", "Pointer",
  "Basset hound", "Lhasa apso", "Samoyedo", "Bernés de la montaña", "Cane corso", "Fila brasileiro",
  "Perro de agua", "Ovejero patagónico", "Ovejero blanco suizo",
];

export var CAT_BREEDS = [
  "Mestizo", "Común europeo", "Siamés", "Persa", "Angora", "Maine coon", "Bengalí", "Ragdoll", "Británico de pelo corto",
  "Sphynx", "Azul ruso", "Abisinio", "Birmano", "Scottish fold", "Noruego del bosque", "Himalayo",
];

/** The suggestions for a species (`perro`, `gato`; anything else gets both lists). */
export function breeds(species) {
  var s = String(species || "").toLowerCase();
  if (s === "perro") return DOG_BREEDS;
  if (s === "gato") return CAT_BREEDS;
  return DOG_BREEDS.concat(CAT_BREEDS.filter(function (b) { return DOG_BREEDS.indexOf(b) < 0; }));
}

/* The breed list is stored and matched in Spanish (a free-text field: what a person types is kept as typed);
   the visitor sees each known breed in their language through `animal.breed.<slug>` and typing the shown
   name stores the Spanish one, so the desk and the panel read the same word. */
function fold(s) { return String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
export function breedKey(name) { return "animal.breed." + fold(name).replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, ""); }
var ALL = DOG_BREEDS.concat(CAT_BREEDS.filter(function (b) { return DOG_BREEDS.indexOf(b) < 0; }));

/** A breed as the visitor reads it: the translation of a known breed, anything else as it was typed. */
export function breedLabel(name, T) {
  var n = String(name || "");
  if (!T || !n) return n;
  var known = ALL.filter(function (b) { return fold(b) === fold(n); })[0];
  return known ? T(breedKey(known), null, known) : n;
}

/** What is stored for what the visitor typed: the Spanish name when it is a known breed's shown name. */
export function breedValue(text, T) {
  var n = String(text || "").trim();
  if (!T || !n) return n;
  var known = ALL.filter(function (b) { return fold(breedLabel(b, T)) === fold(n); })[0];
  return known || n;
}

/** `<option>` markup for a `<datalist>` of the species' breeds, in the visitor's language when `T` is given. */
export function breedOptionsHtml(species, T) {
  return breeds(species).map(function (b) { return '<option value="' + String(breedLabel(b, T)).replace(/"/g, "&quot;") + '"></option>'; }).join("");
}
