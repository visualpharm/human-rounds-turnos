// support-chat.mjs — «Escribir a soporte», the second thing in the panel's
// «Ayuda» window after the tips (admin-help.mjs; admin_panel/support_chat.py):
// a question from a doctor or the desk about the system goes to the support
// desk's Chatwoot inbox. The base template renders the button only when the
// installation has its Chatwoot settings; this module shows it and owns it.
//
// - While Chatwoot loads the button stays enabled (aria-busy; a second press
//   is ignored) and the window and the screen behind it stay usable — never
//   a greyed-out control. Once the chat opens, the
//   «Ayuda» window closes (`help:close`), so the two never stack.
//
// - The Chatwoot SDK is NOT loaded with the page: every SDK start makes a
//   Chatwoot contact, so it starts on the first press. The one exception: the
//   same staff member opened the chat in this browser in the last 2 hours
//   (our own mark plus Chatwoot's `cw_conversation` cookie) — then the SDK
//   comes with the page, so a reply that came while away shows as unread.
//   That preload sends nothing: the attributes go only with a press.
// - A browser shared by two staff members: when the mark names someone else,
//   Chatwoot's session cookies are dropped before its SDK starts, so nobody
//   reads or continues another person's conversation.
// - Chatwoot itself records the page's address as where a conversation
//   started; panel addresses carry screen, doctor, catalog or report ids,
//   never a patient's data.
// - Chatwoot's own bubble is hidden: our button opens and closes its window.
// - What goes with the conversation comes from GET /api/admin/support-chat
//   (name, role, installation, language — never a patient's data) plus the
//   screen: the `/admin/<screen>` path only, no query, no ids.

const SCREEN_RE = /^\/admin(?:\/[a-z][a-z0-9-]{0,40})?/;
const MARK_KEY = "hr-support-chat";
const MARK_TTL_MS = 2 * 60 * 60 * 1000;

export function screenOf(pathname) {
  const m = SCREEN_RE.exec(String(pathname || ""));
  return m ? m[0] : "/admin";
}

export function attributesFor(cfg, pathname) {
  return { ...(cfg.attributes || {}), screen: screenOf(pathname) };
}

// What setUser() gets: the name, plus Chatwoot's identity-validation hash when
// the server has the inbox's key (no key → no hash, the widget still works).
export function userFor(cfg) {
  const user = { name: cfg.name };
  if (cfg.identifier_hash) user.identifier_hash = cfg.identifier_hash;
  return user;
}

function readMark() {
  try {
    const m = JSON.parse(window.localStorage.getItem(MARK_KEY) || "null");
    return m && typeof m.at === "number" ? m : null;
  } catch (_) { return null; }
}

function writeMark(cfg) {
  try { window.localStorage.setItem(MARK_KEY, JSON.stringify({ id: cfg.identifier || "", signed: !!cfg.identifier_hash, at: Date.now() })); } catch (_) { /* private mode */ }
}

function clearMark() {
  try { window.localStorage.removeItem(MARK_KEY); } catch (_) { /* private mode */ }
}

// The mark says whose Chatwoot session this browser holds; another person's → reset.
export function sameOwner(mark, cfg) {
  // `signed`: whether the session started with an identity hash (never the hash
  // itself). A session cached before the server had the key is reset too.
  return !mark || ((mark.id || "") === ((cfg && cfg.identifier) || "")
    && !!mark.signed === !!(cfg && cfg.identifier_hash));
}

export function freshMark(mark, now) {
  return !!mark && now - mark.at >= 0 && now - mark.at < MARK_TTL_MS;
}

// Chatwoot keeps its session in two cookies on the panel's own host
// (`cw_conversation`, `cw_user_<token>`). Removed before the SDK starts, the
// next staff member starts a fresh session instead of the previous one's.
export function forgetSession(cfg, doc) {
  const d = doc || document;
  for (const name of ["cw_conversation", "cw_user_" + ((cfg && cfg.website_token) || "")]) {
    d.cookie = name + "=; Max-Age=0; path=/; SameSite=Lax";
  }
}

let scriptAdded = false;
let pendingConversation = null;

function loadSdk(cfg) {
  return new Promise((resolve, reject) => {
    if (window.$chatwoot && window.$chatwoot.hasLoaded) { resolve(window.$chatwoot); return; }
    const timer = setTimeout(() => reject(new Error("chatwoot timeout")), 15000);
    window.addEventListener("chatwoot:ready", () => { clearTimeout(timer); resolve(window.$chatwoot); }, { once: true });
    // After a timeout the script may still arrive: wait for it, never add a second one.
    if (scriptAdded) return;
    scriptAdded = true;
    window.chatwootSettings = {
      hideMessageBubble: true,
      locale: cfg.locale || "es",
      position: "right",
      type: "standard",
    };
    const s = document.createElement("script");
    s.src = cfg.base_url + "/packs/js/sdk.js";
    s.async = true;
    const failed = err => { scriptAdded = false; s.remove(); clearTimeout(timer); reject(err); };
    s.onload = () => {
      try {
        window.chatwootSDK.run({ websiteToken: cfg.website_token, baseUrl: cfg.base_url });
      } catch (err) { failed(err); }
    };
    s.onerror = () => failed(new Error("chatwoot sdk"));
    document.head.appendChild(s);
    // A first conversation is created by the first message, after identify():
    // it gets the press's attributes then.
    window.addEventListener("chatwoot:on-message", () => {
      if (!pendingConversation || !window.$chatwoot) return;
      const attrs = pendingConversation;
      pendingConversation = null;
      try { window.$chatwoot.setConversationCustomAttributes(attrs); } catch (_) { /* best effort */ }
    });
  });
}

function identify(cw, cfg) {
  const attrs = attributesFor(cfg, location.pathname);
  pendingConversation = attrs;
  // No identifier on the demo (shared logins): each browser stays its own contact.
  if (cfg.identifier) {
    try { cw.setUser(cfg.identifier, userFor(cfg)); } catch (_) { /* best effort */ }
  }
  try { cw.setCustomAttributes(attrs); } catch (_) { /* best effort */ }
  try { cw.setConversationCustomAttributes(attrs); } catch (_) { /* no conversation yet */ }
  try { if (cfg.locale) cw.setLocale(cfg.locale); } catch (_) { /* best effort */ }
}

export function mount(button) {
  if (!button) return null;
  let cfg = null, config = null;
  // A second press while Chatwoot loads is ignored, but the button stays
  // enabled — never a greyed-out control (staff round 5 H2).
  // While it loads the button says so («Conectando…», data-connecting).
  let busy = false, label = null;
  const done = () => {
    busy = false;
    button.removeAttribute("aria-busy");
    if (label !== null) { button.textContent = label; label = null; }
  };
  const fail = () => {
    done();
    if (typeof window.toast === "function" && button.dataset.error) window.toast(button.dataset.error);
  };
  const getConfig = () => {
    if (!config) {
      config = fetch("/api/admin/support-chat", { credentials: "same-origin", headers: { Accept: "application/json" } })
        .then(r => (r.ok ? r.json() : Promise.reject(new Error("support-chat " + r.status))))
        .then(data => {
          if (!data || !data.enabled) { button.hidden = true; return Promise.reject(new Error("off")); }
          cfg = data;
          return cfg;
        })
        .catch(err => { if (String(err && err.message) !== "off") config = null; throw err; });
    }
    return config;
  };
  button.addEventListener("click", () => {
    if (busy) return;
    busy = true;
    button.setAttribute("aria-busy", "true");
    if (button.dataset && button.dataset.connecting) { label = button.textContent; button.textContent = button.dataset.connecting; }
    getConfig().then(c => {
      const loaded = window.$chatwoot && window.$chatwoot.hasLoaded;
      // Someone else's session in this browser: start clean (the SDK is not
      // running yet on a fresh page, so its cookies are simply dropped).
      if (!loaded && !sameOwner(readMark(), c)) { forgetSession(c); clearMark(); }
      return loadSdk(c);
    }).then(cw => {
      // Attributes go when the window opens, not when it closes.
      if (!cw.isOpen) identify(cw, cfg);
      writeMark(cfg);
      const opening = !cw.isOpen;
      cw.toggle();
      done();
      if (opening && typeof CustomEvent === "function") button.dispatchEvent(new CustomEvent("help:close", { bubbles: true }));
    }).catch(err => {
      if (String(err && err.message) !== "off") fail(); else done();
    });
  });
  button.hidden = false;
  const mark = readMark();
  // Preload only for the same person; another one's session waits for the
  // press, which drops it before the SDK starts.
  if (/(?:^|;\s*)cw_conversation=/.test(document.cookie) && freshMark(mark, Date.now())) {
    getConfig().then(c => (sameOwner(mark, c) ? loadSdk(c) : null)).catch(() => {});
  }
  return button;
}

if (typeof document !== "undefined") mount(document.querySelector("[data-support-chat]"));
