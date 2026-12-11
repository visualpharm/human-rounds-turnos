/* admin-combo.mjs — the admin panel's typeable combo box (input + filterable
   list), extracted from admin-app.js on 2026-08-21 so admin-content.js (and
   any future direct /admin/<screen> page) can render and operate the widget
   WITHOUT loading the legacy queue controller.

   This file is the ONLY source of the combo's markup, keyboard, pointer and
   focus behavior. Consumers never re-implement `.cmb` / `.cmb-in` /
   `.cmb-list` — they call the boundary below and the document-level
   listeners installed here drive every combo on the page, whoever painted
   it. The CSS stays where it was (admin.html and templates/admin/base.html:
   "combos tipeables"); this module owns behavior, not design.

   Boundary (named ES-module exports — the complete, stable surface):
     html(cls, items, value, display, placeholder, title, id?, label?) -> string
         The control. `cls` is the class of the hidden <input> that carries
         the canonical value (consumers read it: .svc-sel, .med-sel,
         .fr-svc-sel, .pat-medico-sel) and fires a real 'change' on pick.
         items = [{v, t, s?, k?}] — value, visible text, subtitle, hidden
         search keywords. `id` names the text field so a consumer's
         <label for> reaches it; with no label on screen `label` becomes its
         aria-label, else the placeholder names it (`title` is a tooltip).
         The field is an ARIA combobox over a listbox (WAI-ARIA 1.2 pattern):
         aria-expanded follows the list, ↑/↓ (PageUp/PageDown: ten) move
         aria-activedescendant, Enter, a pointer or a screen reader's click
         picks, Escape closes the open list and stops there — the dialog or
         panel around it keeps its own Escape for the next press. The
         listbox has the field's name and a polite status says how many
         options the list holds after each open or keystroke.
     register(cls, policy)
         Per-hidden-class behavior. policy.freeText: typed text that matches
         no item is accepted as the value (the queue's "Médico"); default is
         catalog-only — free text reverts to the last valid display.
         policy.emptyHtml(q, box) -> html|'' : what the open list says when
         nothing matches; '' falls back to the shared "Sin resultados".
     parts(box), filter(items, q), open(box, q), pick(box, el), close(box)
         The behavior pieces, exported for tests and for a consumer that has
         to repaint a list it already drew. Nothing else is public.
   Consumers import this exact fingerprinted module before their first render.
   It needs nothing at load time; at CALL
   time it imports platform/search.mjs (stemming filter, substring
   as the safety net when ranking returns nothing). Search is a local
   binding from top-level await — never a global, never optional.
   A consumer that needs the combo fails its boot promise when this file is
   missing — never paint a second implementation or publish a global shim. */
"use strict";

  // Same resolver as every module (i18n.js): without window.SanaI18n the
  // Spanish literal wins, never the raw key.
  var I18n = await (
      (typeof window !== "undefined" && window.SANA_STATIC && window.SANA_STATIC["platform/i18n.mjs"])
        ? import(window.SANA_STATIC["platform/i18n.mjs"])
        : import(new URL("./i18n.mjs", import.meta.url))
    );
    function T(key, vars, fallback) {
    return I18n ? I18n.t(key, vars, fallback) : (fallback || key);
  }
  var Search = await (
    (typeof window !== "undefined")
      ? ((window.SANA_STATIC && window.SANA_STATIC["platform/search.mjs"])
        ? import(window.SANA_STATIC["platform/search.mjs"])
        : Promise.reject(new Error("[static] platform/search.mjs is not in window.SANA_STATIC")))
      : import(new URL("./search.mjs", import.meta.url))
  );
  const esc = s => String(s==null?'':s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function _norm(s){
    return String(s||'').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g,'');
  }

  // --- per-class policies ----------------------------------------------------
  // Keyed by the class of the hidden <input> (the one consumers already read),
  // so a consumer declares HOW its combo closes and what its empty list says
  // without the widget knowing the consumer. Unregistered classes get the
  // strict default: catalog-only value, shared "Sin resultados".
  const POLICIES = Object.create(null);
  export function register(cls, policy){
    if(!cls || typeof cls !== 'string') throw new Error('admin-combo.register: cls must be a hidden-input class name');
    POLICIES[cls] = Object.assign({}, POLICIES[cls] || {}, policy || {});
  }
  function policyOf(hid){
    if(!hid || !hid.classList) return {};
    for(const cls of Object.keys(POLICIES)){
      if(hid.classList.contains(cls)) return POLICIES[cls];
    }
    return {};
  }

  // --- combo box (input + filterable list) -----------------------------------
  // "Route to" and "Doctor" are typeable combo boxes (the product owner, 2026-07-19):
  // focus opens the complete list, typing filters without accents, and arrow
  // keys plus Enter select an item. The canonical value lives in a hidden
  // input that preserves the consumer's class (.svc-sel/.med-sel) and emits a
  // real change event after a selection.
  // Every list needs an id the field can point at (aria-controls) and its
  // options a stable prefix (aria-activedescendant); one counter per page
  // (the module loads once, from its fingerprinted URL).
  let SEQ = 0;
  export function html(cls, items, value, display, placeholder, title, id, label){
    const data = esc(JSON.stringify(items));
    const listId = (id || 'cmb-' + (++SEQ)) + '-list';
    // The field's name: a consumer's <label for=id>, else `label`, else the
    // placeholder («Servicio», «Médico: a asignar») — never `title`, a
    // tooltip sentence.
    const name = label ? ` aria-label="${esc(label)}"` : '';
    // The listbox carries the same name: a screen reader that lands in the
    // list (browse mode) says what it is choosing, not a bare «list».
    const listName = (label || placeholder) ? ` aria-label="${esc(label || placeholder)}"` : '';
    // Size from real content (2026-07-20): the selected value and a typical
    // long item must fit in full. Use the 90th percentile rather than the
    // maximum so one outlier does not widen every control. Measure only text
    // that can reach the input: a service's centre subtitle does, while a
    // doctor's availability tail exists only in the wider drop-down list.
    const lens = items.map(x=>((x.t||'') + (/^—/.test(x.s||'') ? '' : ' '+(x.s||''))).length).sort((a,b)=>a-b);
    const p90 = lens.length ? lens[Math.min(lens.length-1, Math.floor(lens.length*0.9))] : 0;
    const largo = Math.max(p90, (display||placeholder||'').length);
    // `ch` is the width of «0»: capitals and the chevron run wider, so +3 cut
    // the last letter of «Tomas Pereyra» (the reference-deployment counterpart, 2026-10-19). +6 fits it.
    const w = Math.min(48, Math.max(15, largo + 6));
    return `<span class="cmb" data-items="${data}" data-disp="${esc(display||'')}" title="${esc(title||'')}">
    <input type="hidden" class="${cls}" value="${esc(value||'')}">
    <input type="text" class="cmb-in"${id ? ` id="${esc(id)}"` : ''} style="width:${w}ch" value="${esc(display||'')}" placeholder="${esc(placeholder||'')}" autocomplete="off" spellcheck="false" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${esc(listId)}"${name}>
    <div class="cmb-list" id="${esc(listId)}" role="listbox"${listName} hidden></div>
    <span class="cmb-count sr-only" role="status" aria-live="polite"></span>
  </span>`;
  }

  // --- combo behavior --------------------------------------------------------
  // Focus opens the full list; typing filters accent-insensitively; arrows,
  // Enter, and pointer input select. The policy registered for the hidden
  // input's class decides how free text and an empty list behave.
  export function parts(box){
    return {hid: box.querySelector('input[type=hidden]'), inp: box.querySelector('.cmb-in'),
            list: box.querySelector('.cmb-list'), items: JSON.parse(box.dataset.items||'[]')};
  }
  // Reuse the patient home's search ranker so professional nouns can match
  // specialty names. Hidden service keywords (`k`) participate just as they
  // do in public search. Plain accent-insensitive substring matching remains
  // the safety net when the ranker discards the complete query.
  export function filter(items, q){
    const nq = _norm(q||'');
    if(!nq) return items;
    if(Search && Search.buscarConPuntaje){
      const r = Search.buscarConPuntaje(items, q,
        it=>({principal:[it.t], resto:[it.s||'', it.k||'']}));
      if(r.length) return r.map(x=>x.row);
    }
    return items.filter(it=>_norm(`${it.t} ${it.s||''} ${it.k||''}`).includes(nq));
  }
  export function open(box, q){
    const {inp, list, items} = parts(box);
    const nq = _norm(q||'');
    const match = filter(items, q);
    const lid = esc(list.id || '');
    // An empty result is one disabled option the field points at, so a
    // screen reader reads «Sin resultados» or the policy's guidance.
    list.innerHTML = match.slice(0,200).map((it,i)=>
      `<div class="cmb-it${i===0&&nq?' sel':''}"${lid?` id="${lid}-${i}"`:''} role="option" aria-selected="${i===0&&nq?'true':'false'}" data-v="${esc(it.v)}" data-t="${esc(it.t)}" data-s="${esc(it.s||'')}">${esc(it.t)}${it.s?` <span class="cmb-sub">${esc(it.s)}</span>`:''}</div>`
    ).join('') || `<div class="cmb-empty"${lid?` id="${lid}-none"`:''} role="option" aria-disabled="true" aria-selected="false">${cmbVacio(box, q)}</div>`;
    shown(inp, list, true);
    const sel = list.querySelector('.sel') || (match.length ? null : list.querySelector('.cmb-empty'));
    if(sel && sel.id) inp.setAttribute('aria-activedescendant', sel.id);
    say(box, Math.min(match.length, 200));
  }

  // How many options the open list holds, said once per open or filter
  // through the combo's own polite status: typing «cardio» answers
  // «3 resultados», so a screen reader user knows the arrows have something
  // to walk (hospital administrator using a screen reader, 2026-11-18).
  function say(box, n){
    const out = box.querySelector('.cmb-count');
    if(!out) return;
    out.textContent = n
      ? I18n.tn("admin.queue.solicitudes.n_resultados", n, { n: n }, "{n} resultado", "{n} resultados")
      : T("admin.queue.solicitudes.sin_resultados", null, "Sin resultados");
  }

  // The list's visibility and what the field announces always move together.
  function shown(inp, list, on){
    list.hidden = !on;
    if(!inp) return;
    inp.setAttribute('aria-expanded', on ? 'true' : 'false');
    inp.removeAttribute('aria-activedescendant');
  }
  // The keyboard's active option: `.sel` paints it, aria-selected and the
  // field's aria-activedescendant say it.
  function activate(inp, its, j){
    its.forEach((x,k)=>{
      x.classList.toggle('sel', k===j);
      x.setAttribute('aria-selected', k===j ? 'true' : 'false');
    });
    if(its[j] && its[j].id) inp.setAttribute('aria-activedescendant', its[j].id);
  }

  // A consumer policy may replace the generic empty result with useful domain
  // guidance. An empty policy response falls back to the shared message.
  function cmbVacio(box, q){
    const hid = box.querySelector('input[type=hidden]');
    const pol = policyOf(hid);
    if(typeof pol.emptyHtml === 'function'){
      const html = pol.emptyHtml(q, box);
      if(html) return html;
    }
    return '<div class="cmb-none">'+esc(T("admin.queue.solicitudes.sin_resultados", null, "Sin resultados"))+'</div>';
  }
  export function pick(box, el){
    const {hid, inp, list} = parts(box);
    // A service's centre subtitle ("Hospital de Pinamar") disambiguates two
    // services with the same name, so it stays in the closed control. A
    // doctor's availability tail ("— libre …") only orients the open list: the
    // closed control shows the name alone (same rule html() sizes by).
    const sub = el.dataset.s || '';
    const disp = el.dataset.t + (sub && !/^—/.test(sub) ? ' '+sub : '');
    inp.value = disp;
    box.dataset.disp = disp;
    shown(inp, list, false);
    if(hid.value !== el.dataset.v){
      hid.value = el.dataset.v;
      hid.dispatchEvent(new Event('change', {bubbles:true}));
    }
  }
  export function close(box){
    const {hid, inp, list} = parts(box);
    shown(inp, list, false);
    const txt = inp.value.trim();
    const disp = box.dataset.disp || '';
    if(txt === disp) return;
    if(!txt){ hid.value=''; box.dataset.disp=''; hid.dispatchEvent(new Event('change',{bubbles:true})); return; }
    if(policyOf(hid).freeText){
      // Free text is allowed for this registered policy.
      hid.value = txt; box.dataset.disp = txt;
      hid.dispatchEvent(new Event('change', {bubbles:true}));
    }else{
      inp.value = disp;   // The value must come from the catalog.
    }
  }
  function install(doc){
    // Escape on an open list closes the list and ends there. Capture phase:
    // it runs before a document-level Escape of the dialog around the combo
    // («Crear turno» closes on Escape), which then never sees it; with the
    // list already closed the key travels on and closes the dialog. An
    // Escape that cancels an IME composition is the input method's.
    doc.addEventListener('keydown', e=>{
      if(e.key!=='Escape' || e.isComposing || !(e.target.classList && e.target.classList.contains('cmb-in'))) return;
      const list = e.target.closest('.cmb').querySelector('.cmb-list');
      if(list.hidden) return;
      e.preventDefault();
      e.stopPropagation();
      shown(e.target, list, false);
    }, true);
    doc.addEventListener('focusin', e=>{
      if(e.target.classList && e.target.classList.contains('cmb-in')){
        const box = e.target.closest('.cmb');
        if(box.dataset && box.dataset.quiet) return;
        e.target.select();
        open(box, '');
      }
    });
    doc.addEventListener('input', e=>{
      if(e.target.classList && e.target.classList.contains('cmb-in'))
        open(e.target.closest('.cmb'), e.target.value);
    });
    doc.addEventListener('keydown', e=>{
      if(!(e.target.classList && e.target.classList.contains('cmb-in'))) return;
      const box = e.target.closest('.cmb'), list = box.querySelector('.cmb-list');
      const arrow = e.key==='ArrowDown' || e.key==='ArrowUp';
      // A closed list reopens on an arrow: with the text still typed (after
      // Escape) it reopens filtered by it, with the chosen value the full list.
      if(arrow && list.hidden){
        e.preventDefault();
        const txt = e.target.value.trim();
        open(box, txt && txt !== (box.dataset.disp || '') ? e.target.value : '');
        return;
      }
      const its = [...list.querySelectorAll('.cmb-it')];
      if(!its.length) return;
      // PageDown/PageUp jump ten options: a 120-service list walked one
      // arrow at a time is two minutes of listening.
      const page = (e.key==='PageDown' || e.key==='PageUp') && !list.hidden;
      if(arrow || page){
        e.preventDefault();
        const i = its.findIndex(x=>x.classList.contains('sel'));
        // Nothing active yet (the full list after focus): any key starts on the first option.
        const step = page ? 10 : 1;
        const j = i < 0 ? 0 : (e.key==='ArrowDown' || e.key==='PageDown')
          ? Math.min(i+step, its.length-1) : Math.max(i-step, 0);
        activate(e.target, its, j);
        its[j].scrollIntoView({block:'nearest'});
      }else if(e.key==='Enter'){
        const sel = its.find(x=>x.classList.contains('sel')) || (its.length===1 && its[0]);
        if(sel && !list.hidden){ e.preventDefault(); pick(box, sel); }
      }
    });
    doc.addEventListener('pointerdown', e=>{
      const it = e.target.closest('.cmb-it');
      if(it){ e.preventDefault(); pick(it.closest('.cmb'), it); return; }
    });
    // A screen reader in browse mode activates an option with a bare `click`
    // (no pointerdown): without this the list closed on focusout and the
    // choice was lost. After a pointer pick the list is already closed, so
    // the click that follows picks nothing twice.
    doc.addEventListener('click', e=>{
      const it = e.target && e.target.closest ? e.target.closest('.cmb-it') : null;
      if(!it) return;
      const box = it.closest('.cmb'), list = box && box.querySelector('.cmb-list');
      if(!list || list.hidden) return;
      e.preventDefault();
      pick(box, it);
      // Back to the field unless the consumer's change handler already moved
      // focus on purpose (Derivar hides the field and returns to its button).
      // The focusin of that return must not reopen the list just closed.
      const inp = box.querySelector('.cmb-in');
      if(inp && inp.focus && (!doc.activeElement || doc.activeElement === doc.body)){
        box.dataset.quiet = '1';
        inp.focus();
        delete box.dataset.quiet;
      }
    });
    doc.addEventListener('focusout', e=>{
      if(e.target.classList && e.target.classList.contains('cmb-in')){
        const box = e.target.closest('.cmb');
        setTimeout(()=>{ if(!box.contains(doc.activeElement)) close(box); }, 120);
      }
    });
  }

if (typeof document !== "undefined" && document && document.addEventListener) install(document);
