/* static/platform/a11y.mjs — the keyboard layer every page shares (the panel
   through templates/admin/base.html, the patient site through nav.mjs).

   1. «Saltar al contenido»: the first Tab stop of the page, visible only
      while focused, moves focus to the page's <main> (its title when the
      page has no <main>).
   2. Modal windows: any element that says role="dialog" aria-modal="true"
      (the queue's card, «Crear turno», the calendar's card, the wiki editor
      on a phone, the photo viewer, the account's side panels) keeps Tab
      inside it, takes focus when it opens and gives it back to the control
      that opened it when it closes. Escape presses the window's own close
      control when the window did not close by itself. A native <dialog>
      opened with showModal() already does all of this and is left alone.

   3. A text the layout cuts says itself whole on hover (the product owner,
      2026-11-30: «wherever the text is cut, hovering writes it whole»): any
      element cut by `text-overflow: ellipsis` or a line clamp gets its whole
      text as its title while it is cut, and loses it when it fits again. A
      text cut by hand («… » at its start) names the whole in
      `data-clip-full`. New markup uses the classes `hr-clip` (one line) and
      `hr-clip-lines` (`--clip-lines`, two by default) instead of its own
      overflow rules. An element with a title of its own is left alone.

   A window needs no call into this module: the markup is the contract. */

const FOCUSABLE = 'a[href], button, input, select, textarea, summary, iframe, embed, object, audio[controls], video[controls], [tabindex], [contenteditable]';
const MODAL = '[role="dialog"][aria-modal="true"]';
const CLOSERS = "[data-modal-close], .solmod-x, .pz-close, .hr-x";
// A list, a date picker or a side panel a window opens beside itself: its own keys.
const BESIDE = '[role="dialog"], [role="listbox"], [role="menu"], .df-pop';

function shown(el) {
  if (!el || !el.isConnected) return false;
  if (el.closest && el.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
  if (typeof el.getClientRects === "function" && !el.getClientRects().length) return false;
  const view = el.ownerDocument && el.ownerDocument.defaultView;
  return !(view && typeof view.getComputedStyle === "function" && view.getComputedStyle(el).visibility === "hidden");
}

// The stops Tab really makes: of a group of radios only the checked one (the
// first when none is), nothing disabled through its fieldset.
export function focusables(root) {
  const all = Array.from(root.querySelectorAll(FOCUSABLE));
  return all.filter((el) => {
    if (el.disabled || el.getAttribute("tabindex") === "-1" || el.getAttribute("contenteditable") === "false") return false;
    if (typeof el.matches === "function" && el.matches(":disabled")) return false;
    if (el.tagName === "INPUT" && el.type === "hidden") return false;
    if (el.tagName === "INPUT" && el.type === "radio" && el.name && !el.checked) {
      const group = all.filter((o) => o.tagName === "INPUT" && o.type === "radio" && o.name === el.name);
      if (group.some((o) => o.checked) || group[0] !== el) return false;
    }
    return shown(el);
  });
}

/* Where Tab goes from `active` inside a window whose stops are `stops`:
   null = the browser's own move is right. */
export function wrapTarget(stops, active, backwards) {
  if (!stops.length) return undefined;
  const at = stops.indexOf(active);
  if (at < 0) return backwards ? stops[stops.length - 1] : stops[0];
  if (backwards && at === 0) return stops[stops.length - 1];
  if (!backwards && at === stops.length - 1) return stops[0];
  return null;
}

export function openModals(doc) {
  return Array.from(doc.querySelectorAll(MODAL)).filter((el) => el.tagName !== "DIALOG" && shown(el));
}

export function installModals(doc = globalThis.document) {
  if (!doc || !doc.documentElement || doc.__hrModals) return doc && doc.__hrModals;
  let known = [];          // [{ el, opener }] in opening order
  let lastOutside = null;  // the last control that held focus outside every window
  // The window opened last is the one on top, wherever it sits in the page.
  const top = () => {
    const all = openModals(doc);
    const mine = known.filter((m) => all.indexOf(m.el) >= 0);
    return mine.length ? mine[mine.length - 1].el : (all[all.length - 1] || null);
  };
  const inside = (el) => known.some((m) => m.el.contains(el));

  function onFocus(event) {
    const el = event.target;
    if (el && el !== doc.body && el.nodeType === 1 && !el.closest(MODAL)) lastOutside = el;
  }
  // A press that focuses nothing (a button in Safari, a phone) still names the
  // opener; a press on empty page forgets the control used before it.
  function onPress(event) {
    const el = event.target;
    if (!el || el.nodeType !== 1 || el.closest(MODAL)) return;
    lastOutside = el.closest(FOCUSABLE);
  }
  // A window that can hold focus itself (its own tabindex) is read by its
  // name first; otherwise its first control.
  function enter(modal) {
    if (modal.contains(doc.activeElement)) return;
    const marked = modal.querySelector("[autofocus]");
    if (marked) { marked.focus(); return; }
    const first = modal.hasAttribute("tabindex") ? null : focusables(modal)[0];
    if (first) { first.focus(); return; }
    if (!modal.hasAttribute("tabindex")) modal.setAttribute("tabindex", "-1");
    modal.focus();
  }
  function sync() {
    const now = openModals(doc);
    const closed = known.filter((m) => now.indexOf(m.el) < 0);
    now.forEach((el) => {
      if (known.some((m) => m.el === el)) return;
      const active = doc.activeElement;
      const opener = active && active !== doc.body && !el.contains(active) ? active : lastOutside;
      known.push({ el, opener });
      enter(el);
    });
    known = known.filter((m) => now.indexOf(m.el) >= 0);
    // The last one closed decides where focus returns; a window that already
    // put focus somewhere live keeps its choice.
    const last = closed[closed.length - 1];
    if (!last) return;
    const active = doc.activeElement;
    // A window that only stopped being modal (the wiki editor on a wider
    // screen) is still in use: focus inside it is not lost.
    const lost = !active || active === doc.body || !shown(active);
    if (lost && last.opener && shown(last.opener) && typeof last.opener.focus === "function") last.opener.focus();
  }
  function onKey(event) {
    if (event.key === "Tab") {
      const modal = top();
      if (!modal) return;
      const active = doc.activeElement;
      const beside = active && active.closest && !modal.contains(active) && active.closest(BESIDE);
      if (beside) return;
      const target = wrapTarget(focusables(modal), active, event.shiftKey);
      if (target === null) return;
      event.preventDefault();
      if (target) target.focus(); else enter(modal);
      return;
    }
    if (event.key !== "Escape" && event.key !== "Esc") return;
    const modal = top();
    if (!modal || event.defaultPrevented || event.isComposing) return;
    // The window's own Escape runs first; this only covers one without it.
    // and a list or a picker inside it that took the key keeps it to itself.
    setTimeout(() => {
      if (event.defaultPrevented) return;
      if (!shown(modal) || modal.getAttribute("aria-modal") !== "true") return;
      if (!modal.contains(doc.activeElement) && doc.activeElement !== doc.body) return;
      const closer = modal.querySelector(CLOSERS);
      if (closer) closer.click();
    }, 0);
  }

  doc.addEventListener("focusin", onFocus, true);
  doc.addEventListener("keydown", onKey, true);
  doc.addEventListener("pointerdown", onPress, true);
  const Observer = globalThis.MutationObserver;
  const observer = Observer ? new Observer(sync) : null;
  if (observer) {
    observer.observe(doc.documentElement, { childList: true, subtree: true, attributes: true,
      attributeFilter: ["role", "aria-modal", "aria-hidden", "hidden", "inert", "class", "style"] });
  }
  sync();
  doc.__hrModals = {
    sync, inside,
    destroy() {
      doc.removeEventListener("focusin", onFocus, true);
      doc.removeEventListener("keydown", onKey, true);
      doc.removeEventListener("pointerdown", onPress, true);
      if (observer) observer.disconnect();
      delete doc.__hrModals;
    },
  };
  return doc.__hrModals;
}

const SKIP_CSS = ".hr-skip{position:fixed;left:8px;top:8px;z-index:100000;padding:12px 18px;border-radius:10px;" +
  "background:var(--text,#14100c);color:var(--panel,#fff);font-weight:600;font-size:var(--fs-body);line-height:1.2;text-decoration:none;transform:translateY(-200%);}" +
  ".hr-skip:focus,.hr-skip:focus-visible{transform:none;outline:3px solid var(--panel,#fff);outline-offset:-5px;}" +
  "@media print{.hr-skip{display:none;}}";

function skipLabel() {
  const boot = typeof window !== "undefined" && window.SANA_I18N;
  const catalog = boot && boot.catalog;
  // Key presence, never truthiness (docs/architecture/i18n.md).
  return catalog && typeof catalog["nav.skip_to_content"] === "string" ? catalog["nav.skip_to_content"] : "Saltar al contenido";
}

export function installSkipLink(doc = globalThis.document, label = skipLabel()) {
  if (!doc || !doc.body) return null;
  const present = doc.querySelector("a.hr-skip");
  if (present) return present;
  // A page without <main> (the legal texts, the password reset) starts at its title.
  const main = doc.querySelector("main, [role=main]") || doc.querySelector("h1");
  if (!main) return null;
  if (!doc.getElementById("hr-skip-styles")) {
    const style = doc.createElement("style");
    style.id = "hr-skip-styles";
    style.textContent = SKIP_CSS;
    doc.head.appendChild(style);
  }
  if (!main.id) main.id = "contenido";
  const link = doc.createElement("a");
  link.className = "hr-skip";
  link.href = "#" + main.id;
  link.textContent = label;
  link.addEventListener("click", (event) => {
    // The target is looked up at the press (a screen may have redrawn it).
    const to = (main.isConnected && main) || doc.querySelector("main, [role=main]") || doc.querySelector("h1");
    if (!to) return;
    // Focus moves; the address keeps its hash (the wizards read it).
    event.preventDefault();
    if (!to.hasAttribute("tabindex")) to.setAttribute("tabindex", "-1");
    to.focus({ preventScroll: true });
    // Scrolled only when the content is off screen: at the top of a page it
    // already shows, and a jump would put its title under the header.
    const box = typeof to.getBoundingClientRect === "function" ? to.getBoundingClientRect() : null;
    const view = doc.defaultView;
    if (box && view && (box.top < 0 || box.top > view.innerHeight) && typeof to.scrollIntoView === "function") to.scrollIntoView({ block: "start" });
  });
  doc.body.insertBefore(link, doc.body.firstChild);
  return link;
}

const CLIP_CSS = ""
  + ".hr-clip{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}"
  + ".hr-clip-lines{display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:var(--clip-lines,2);overflow:hidden;}";
const CLIP_OURS = "data-clip-title";
// How far above the pointer a cut box is looked for (a mark inside a link inside a cell).
const CLIP_DEPTH = 5;

function cutByLayout(el, view) {
  if (el.scrollWidth - el.clientWidth <= 1 && el.scrollHeight - el.clientHeight <= 1) return false;
  const style = view && typeof view.getComputedStyle === "function" ? view.getComputedStyle(el) : null;
  if (!style) return false;
  const clamp = style.webkitLineClamp || (typeof style.getPropertyValue === "function" ? style.getPropertyValue("-webkit-line-clamp") : "");
  return style.textOverflow === "ellipsis" || (!!clamp && clamp !== "none");
}

// The one rule of a cut text: the whole text is its title exactly while it is
// cut. Returns the title the element ends up with through this rule, or "".
export function clipTitle(el, view = globalThis.window) {
  if (!el || typeof el.getAttribute !== "function") return "";
  const ours = el.hasAttribute(CLIP_OURS);
  if (el.hasAttribute("title") && !ours) return "";
  const byHand = el.getAttribute("data-clip-full");
  const whole = String(byHand || el.textContent || "").replace(/\s+/g, " ").trim();
  if (whole && (byHand || cutByLayout(el, view))) {
    if (el.getAttribute("title") !== whole) el.setAttribute("title", whole);
    if (!ours) el.setAttribute(CLIP_OURS, "");
    return whole;
  }
  if (ours) { el.removeAttribute("title"); el.removeAttribute(CLIP_OURS); }
  return "";
}

export function installClipTitles(doc = globalThis.document) {
  if (!doc || !doc.documentElement || doc.documentElement.hasAttribute("data-clip-titles")) return;
  doc.documentElement.setAttribute("data-clip-titles", "");
  if (doc.head && !doc.getElementById("hr-clip-styles")) {
    const style = doc.createElement("style");
    style.id = "hr-clip-styles";
    style.textContent = CLIP_CSS;
    doc.head.appendChild(style);
  }
  doc.addEventListener("mouseover", (event) => {
    let el = event.target && event.target.nodeType === 1 ? event.target : event.target && event.target.parentElement;
    for (let n = 0; el && el !== doc.body && n < CLIP_DEPTH; n++, el = el.parentElement) clipTitle(el, doc.defaultView);
  }, { passive: true });
}

export function install(doc = globalThis.document) {
  if (!doc || !doc.documentElement) return;
  const run = () => { installSkipLink(doc); installModals(doc); installClipTitles(doc); };
  if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", run, { once: true });
  else run();
}

if (typeof document !== "undefined" && typeof window !== "undefined") install(document);
