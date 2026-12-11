/* static/platform/choice-tiles.mjs — the patient forms' big choice buttons and
   their one-line number field (Ivan, 2026-11-28: nobody likes filling rows
   of inputs; two big buttons with icons and captions under them; the weight
   on one line). One component for every patient form: the family form
   (dependents.mjs), sign-up and profile (account-form.mjs), the animal form
   (account-animals.mjs).

   The tiles are NATIVE radio inputs inside labels: the form reads them the
   way it read a <select> or a segmented control (`input[name=X]:checked`),
   keyboard and screen readers get a real radiogroup, and nothing about the
   data or its validation changes. Icons are Icons8 files in /static/icons,
   painted by mask with the text colour.

   Pure functions, no imports, no globals: safe to load through
   window.SANA_STATIC and to import from a node test.

   API
     tilesHtml({name, options:[{value,label,icon?}], value?, label?, id?, size?})
       size "lg" = two or three wide tiles with a big icon (dog / cat).
     unitRowHtml({id, label, unit, maxlength?, value?, unknownLabel?, inputmode?})
       «Peso [__] kg  No sé»: the field is as wide as its content; «No sé»
       is a toggle (#<id>-unknown) that clears and locks the field.
     wireUnitRow(host, id)   — the «No sé» toggle's behaviour.
     injectStyle(doc?)       — idempotent <style id="ct-style">.
*/

function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
  });
}

function icon(file) {
  if (!file) return "";
  var url = "/static/icons/" + esc(file);
  return '<span class="ct-ico" aria-hidden="true" style="-webkit-mask-image:url(' + url +
    ');mask-image:url(' + url + ')"></span>';
}

export function tilesHtml(opts) {
  opts = opts || {};
  var name = esc(opts.name || "choice");
  var options = opts.options || [];
  var current = opts.value == null ? null : String(opts.value);
  var withIcons = options.some(function (o) { return !!o.icon; });
  var cls = "ct-tiles" + (opts.size === "lg" ? " ct-lg" : "") + (withIcons ? "" : " ct-plain");
  // A visible question above the tiles names the group (labelledBy = its id);
  // the plain aria-label is only for a group without one.
  return '<div class="' + cls + '"' +
    (opts.id ? ' id="' + esc(opts.id) + '"' : "") + ' role="radiogroup"' +
    (opts.labelledBy ? ' aria-labelledby="' + esc(opts.labelledBy) + '"'
      : opts.label ? ' aria-label="' + esc(opts.label) + '"' : "") + ">" +
    options.map(function (o) {
      var v = String(o.value);
      return '<label class="ct-tile"><input type="radio" name="' + name + '" value="' + esc(v) + '"' +
        (current === v ? " checked" : "") + '><span class="ct-face">' + icon(o.icon) +
        '<span class="ct-lab">' + esc(o.label) + "</span></span></label>";
    }).join("") + "</div>";
}

export function unitRowHtml(opts) {
  opts = opts || {};
  var id = esc(opts.id || "ct-unit");
  var n = Math.max(1, Math.min(12, +opts.maxlength || 2));
  return '<div class="ct-unit">' +
    (opts.label ? '<label class="ct-unit-lab" for="' + id + '">' + esc(opts.label) + "</label>" : "") +
    '<span class="ct-unit-box"><input class="ct-unit-in" id="' + id + '" inputmode="' +
    esc(opts.inputmode || "decimal") + '" autocomplete="off" maxlength="' + n + '" style="width:calc(' + n +
    'ch + 26px)"' + (opts.value != null && opts.value !== "" ? ' value="' + esc(opts.value) + '"' : "") + ">" +
    (opts.unit ? '<span class="ct-unit-u">' + esc(opts.unit) + "</span>" : "") + "</span>" +
    (opts.unknownLabel
      ? '<label class="ct-unknown"><input type="checkbox" id="' + id + '-unknown"><span>' + esc(opts.unknownLabel) + "</span></label>"
      : "") +
    "</div>";
}

export function wireUnitRow(host, id) {
  var root = host || (typeof document !== "undefined" ? document : null);
  if (!root) return;
  var input = root.querySelector("#" + id), box = root.querySelector("#" + id + "-unknown");
  if (!input || !box || box._ctWired) return;
  box._ctWired = true;
  box.addEventListener("change", function () {
    if (box.checked) input.value = "";
    input.disabled = box.checked;
  });
  input.addEventListener("input", function () { if (input.value && box.checked) { box.checked = false; input.disabled = false; } });
}

export var CSS =
  ".ct-tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(86px,1fr));gap:8px;max-width:520px}" +
  ".ct-tiles.ct-plain{grid-template-columns:repeat(auto-fit,minmax(92px,1fr))}" +
  ".ct-tiles.ct-lg{grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;max-width:360px}" +
  ".ct-tile{position:relative;display:block;cursor:pointer}" +
  ".ct-tile input{position:absolute;opacity:0;width:1px;height:1px;margin:0}" +
  ".ct-face{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:7px;min-height:52px;height:100%;box-sizing:border-box;" +
  "padding:12px 2px 10px;border:1.5px solid var(--border-strong);border-radius:14px;background:var(--panel);color:var(--text);text-align:center;transition:border-color .12s,background .12s}" +
  ".ct-plain .ct-face{padding:12px 8px}" +
  ".ct-lg .ct-face{padding:20px 10px 16px;gap:10px;border-radius:18px}" +
  ".ct-ico{display:block;width:32px;height:32px;background-color:currentColor;-webkit-mask-position:center;mask-position:center;" +
  "-webkit-mask-size:contain;mask-size:contain;-webkit-mask-repeat:no-repeat;mask-repeat:no-repeat}" +
  ".ct-lg .ct-ico{width:52px;height:52px}" +
  ".ct-lab{font-size:var(--fs-body);font-weight:600;line-height:1.2;letter-spacing:-.01em}.ct-lg .ct-lab{font-size:var(--fs-body)}" +
  ".ct-tile:hover .ct-face{border-color:var(--hover-bd-strong);background:var(--hover-bg-soft)}" +
  ".ct-tile input:checked+.ct-face{border-color:var(--accent);background:var(--accent-soft);color:var(--accent-hover,var(--accent))}" +
  ".ct-tile input:checked+.ct-face .ct-lab{color:var(--text)}" +
  ".ct-tile input:focus-visible+.ct-face{outline:2px solid var(--focus-border,#0e8b50);outline-offset:2px}" +
  ".ct-unit{display:flex;flex-wrap:wrap;align-items:center;gap:10px 12px}" +
  ".ct-unit-lab{font-size:var(--fs-body);font-weight:600;color:var(--text)}" +
  ".ct-unit-box{display:inline-flex;align-items:center;gap:8px}" +
  ".ct-unit-in{font:inherit;font-size:var(--fs-block);text-align:center;padding:10px 8px;border:1.5px solid var(--border-strong);border-radius:10px;background:var(--panel);color:var(--text);box-sizing:border-box}" +
  ".ct-unit-in:disabled{opacity:.45}" +
  ".ct-unit-u{font-size:var(--fs-body);color:var(--text)}" +
  ".ct-unknown{position:relative;cursor:pointer}.ct-unknown input{position:absolute;opacity:0;width:1px;height:1px;margin:0}" +
  ".ct-unknown span{display:inline-block;padding:9px 14px;border:1.5px solid var(--border-strong);border-radius:999px;font-size:var(--fs-body);color:var(--text)}" +
  ".ct-unknown input:checked+span{border-color:var(--accent);background:var(--accent-soft);font-weight:600}" +
  ".ct-unknown input:focus-visible+span{outline:2px solid var(--focus-border,#0e8b50);outline-offset:2px}";

export function injectStyle(doc) {
  var d = doc || (typeof document !== "undefined" ? document : null);
  if (!d || d.getElementById("ct-style")) return;
  var st = d.createElement("style");
  st.id = "ct-style";
  st.textContent = CSS;
  (d.head || d.documentElement).appendChild(st);
}
