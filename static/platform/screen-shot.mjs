// screen-shot.mjs — a picture of what the person sees, drawn by the browser itself: no
// library, no permission prompt, nothing leaves until the caller sends it. «Tu opinión»
// attaches it to a staff message (admin-opinion.mjs).
//
// How: a copy of the page (its form values, its scroll position, its own style sheets with
// the images they name inlined) is laid inside an SVG <foreignObject> the size of the
// window, the SVG is loaded as an image and painted on a canvas. An image like that cannot
// fetch anything, so every picture and font the screen shows travels inside it as data.
//
// Fail soft: whatever goes wrong (a browser that will not paint it, a slow page), the
// answer is null and the message goes without the picture.

const XHTML = 'http://www.w3.org/1999/xhtml';
const SVG = 'http://www.w3.org/2000/svg';
const STATE_PSEUDO = /:(hover|active|focus-visible|focus-within|focus|visited|target)\b/;
const PSEUDO_ELEMENT = /::?(before|after|placeholder|marker|selection|backdrop|first-line|first-letter|file-selector-button|-webkit-[\w-]+|-moz-[\w-]+)(\([^)]*\))?/g;
const URL_IN_CSS = /url\(\s*(?:"([^"]*)"|'([^']*)'|([^)"']*))\s*\)/g;

const dataUrls = new Map();

function asDataUrl(url) {
  if (!dataUrls.has(url)) {
    dataUrls.set(url, fetch(url, { credentials: 'same-origin' })
      .then(response => (response.ok ? response.blob() : null))
      .then(blob => blob && new Promise(resolve => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result));
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(blob);
      }))
      .catch(() => null)
      // A file that failed once is asked for again by the next picture.
      .then(data => { if (!data) dataUrls.delete(url); return data; }));
  }
  return dataUrls.get(url);
}

// `url(...)` → the same value with what it names inlined; a fragment, a data URL or
// another site's file stays as it is.
async function inlineUrls(css, base) {
  const wanted = new Map();
  css.replace(URL_IN_CSS, (whole, a, b, c) => {
    const raw = (a ?? b ?? c ?? '').trim();
    if (!raw || raw.startsWith('data:') || raw.startsWith('#')) return whole;
    try {
      const absolute = new URL(raw, base);
      if (absolute.origin === location.origin) wanted.set(whole, absolute.href);
    } catch { /* not a URL: left alone */ }
    return whole;
  });
  if (!wanted.size) return css;
  const resolved = new Map();
  await Promise.all([...wanted].map(async ([whole, href]) => {
    const data = await asDataUrl(href);
    if (data) resolved.set(whole, 'url("' + data + '")');
  }));
  return css.replace(URL_IN_CSS, whole => resolved.get(whole) || whole);
}

const unquote = value => String(value || '').trim().replace(/^["']|["']$/g, '');
const faceKey = (family, weight, style, range) =>
  [unquote(family).toLowerCase(), String(weight || '').trim(), String(style || '').trim(), String(range || '').replace(/\s+/g, '').toLowerCase()].join('|');

function loadedFaces() {
  const faces = new Set();
  try {
    for (const face of document.fonts) {
      if (face.status === 'loaded') faces.add(faceKey(face.family, face.weight, face.style, face.unicodeRange));
    }
  } catch { /* no FontFaceSet: the fallback font is drawn */ }
  return faces;
}

function used(selector) {
  // A rule that paints an image matters only when something on the page wears it; the
  // hover and focus looks are never in a still picture.
  if (STATE_PSEUDO.test(selector)) return false;
  try { return !!document.querySelector(selector.replace(PSEUDO_ELEMENT, '') || '*'); } catch { return true; }
}

// The page's own rules as text. Rules without a url() go as they are; a rule that names a
// file goes only when it is in use, with the file inlined; a font goes only when loaded.
async function ruleText(rule, base, faces) {
  const text = rule.cssText;
  if (rule.type === 5 /* @font-face */) {
    const style = rule.style;
    const key = faceKey(style.getPropertyValue('font-family'), style.getPropertyValue('font-weight') || 'normal',
      style.getPropertyValue('font-style') || 'normal', style.getPropertyValue('unicode-range') || 'U+0-10FFFF');
    return faces.has(key) ? inlineUrls(text, base) : '';
  }
  if (rule.type === 3 /* @import */) {
    try { return rule.styleSheet ? await sheetText(rule.styleSheet, faces) : ''; } catch { return ''; }
  }
  if (rule.cssRules && rule.type !== 1) {
    // A group (@media, @supports, @layer): its own head around its rules, read one by one.
    const head = text.slice(0, text.indexOf('{') + 1);
    const inner = await Promise.all([...rule.cssRules].map(r => ruleText(r, base, faces)));
    return head + inner.join('') + '}';
  }
  if (!text.includes('url(')) return text;
  if (rule.type === 1 && !used(rule.selectorText)) return '';
  return inlineUrls(text, base);
}

async function sheetText(sheet, faces) {
  let rules;
  try { rules = sheet.cssRules; } catch { return ''; }   // another site's sheet
  const base = sheet.href || location.href;
  const media = sheet.media && sheet.media.mediaText;
  if (media && !matchMedia(media).matches) return '';
  const parts = await Promise.all([...rules].map(rule => ruleText(rule, base, faces)));
  return parts.join('\n');
}

// What a copy of the markup does not carry: typed values, ticks, the chosen option, a
// canvas's pixels.
function copyState(source, copy) {
  const from = source.querySelectorAll('input,textarea,select,canvas');
  const to = copy.querySelectorAll('input,textarea,select,canvas');
  for (let i = 0; i < from.length && i < to.length; i += 1) {
    const a = from[i];
    const b = to[i];
    if (a.tagName === 'TEXTAREA') b.textContent = a.value;
    else if (a.tagName === 'SELECT') {
      [...b.options].forEach((option, n) => (n === a.selectedIndex ? option.setAttribute('selected', '') : option.removeAttribute('selected')));
    } else if (a.tagName === 'CANVAS') {
      try {
        const img = document.createElement('img');
        img.src = a.toDataURL();
        img.style.cssText = a.style.cssText;
        img.width = a.clientWidth;
        img.height = a.clientHeight;
        b.replaceWith(img);
      } catch { /* a tainted canvas stays empty */ }
    } else if (a.type === 'checkbox' || a.type === 'radio') {
      if (a.checked) b.setAttribute('checked', ''); else b.removeAttribute('checked');
    } else if (a.type === 'password') b.removeAttribute('value');
    else if (a.type !== 'file') b.setAttribute('value', a.value);
  }
}

// A still picture has no scrolling. The window's own scroll is a shift of the whole page;
// a box scrolled inside the page is shifted by its first child; what the page keeps in
// sight while it scrolls (position:sticky) is pinned where it is seen, over a hidden twin
// that keeps its place in the layout.
function copyScroll(source, copy, scrollX, scrollY) {
  const from = source.querySelectorAll('*');
  const to = copy.querySelectorAll('*');
  const pinned = [];
  for (let i = 0; i < from.length && i < to.length; i += 1) {
    const a = from[i];
    const b = to[i];
    if ((a.scrollTop || a.scrollLeft) && b.firstElementChild) {
      const first = b.firstElementChild;
      first.style.marginTop = 'calc(' + (getComputedStyle(a.firstElementChild).marginTop || '0px') + ' - ' + a.scrollTop + 'px)';
      if (a.scrollLeft) first.style.marginLeft = 'calc(' + (getComputedStyle(a.firstElementChild).marginLeft || '0px') + ' - ' + a.scrollLeft + 'px)';
      b.style.overflow = 'hidden';
      pinned.scrolled = true;
    }
  }
  if (!scrollX && !scrollY && !pinned.scrolled) return;
  for (let i = 0; i < from.length && i < to.length; i += 1) {
    const a = from[i];
    if (getComputedStyle(a).position !== 'sticky') continue;
    if (pinned.some(([parent]) => parent.contains(a))) continue;
    pinned.push([a, to[i]]);
  }
  for (const [a, b] of pinned) {
    const box = a.getBoundingClientRect();
    if (!box.width || !box.height || !b.parentNode) continue;
    const twin = b.cloneNode(true);
    twin.style.visibility = 'hidden';
    twin.removeAttribute('id');
    b.parentNode.insertBefore(twin, b);
    b.style.cssText += ';position:fixed;margin:0;box-sizing:border-box;inset:auto;top:' + box.top + 'px;left:' + box.left
      + 'px;width:' + box.width + 'px;height:' + box.height + 'px;';
  }
}

async function inlineImages(source, copy) {
  const from = source.querySelectorAll('img');
  const to = copy.querySelectorAll('img');
  const jobs = [];
  for (let i = 0; i < from.length && i < to.length; i += 1) {
    const src = from[i].currentSrc || from[i].src;
    const img = to[i];
    img.removeAttribute('srcset');
    img.removeAttribute('loading');
    if (!src || src.startsWith('data:')) continue;
    jobs.push(asDataUrl(src).then(data => { if (data) img.setAttribute('src', data); else img.removeAttribute('src'); }));
  }
  for (const el of copy.querySelectorAll('[style*="url("]')) {
    jobs.push(inlineUrls(el.getAttribute('style'), location.href).then(css => el.setAttribute('style', css)));
  }
  await Promise.all(jobs);
}

function paint(svg, width, height, scale, quality) {
  return new Promise(resolve => {
    const img = new Image();
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#fff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        resolve(canvas.toDataURL('image/jpeg', quality));
      } catch { resolve(null); }
    };
    img.onerror = () => resolve(null);
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
  });
}

async function draw({ exclude, maxWidth, quality }) {
  const root = document.documentElement;
  const width = root.clientWidth || innerWidth;
  const height = innerHeight;
  const { scrollX, scrollY } = window;
  const copy = root.cloneNode(true);
  // Images first: the two steps after it add pictures of their own to the copy (a canvas
  // becomes an <img>, a pinned box gets a twin), and the pairing here is by position.
  const images = inlineImages(root, copy);
  copyState(root, copy);
  copyScroll(root, copy, scrollX, scrollY);
  await images;
  const drop = ['script', 'noscript', 'template', 'iframe', 'link', 'style', 'source', 'video', 'audio', 'object', 'embed']
    .concat(exclude || []).join(',');
  copy.querySelectorAll(drop).forEach(el => el.remove());

  const faces = loadedFaces();
  const sheets = await Promise.all([...document.styleSheets].map(sheet => sheetText(sheet, faces)));
  const style = document.createElement('style');
  // The page is shifted, never scrolled; `:root` is the SVG here, so the page's own root
  // box is told to fill the picture.
  style.textContent = sheets.join('\n')
    + '\nhtml{display:block;width:' + width + 'px;min-height:' + height + 'px;margin:' + (-scrollY) + 'px 0 0 ' + (-scrollX) + 'px !important;}';
  (copy.querySelector('head') || copy).appendChild(style);

  const xml = new XMLSerializer().serializeToString(copy)
    // eslint-disable-next-line no-control-regex
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F￾￿]/g, '');
  // The page's root attributes (theme, language) also go on the SVG: `:root[...]` rules
  // and the custom properties they set are read there and inherited by the page.
  const attrs = [...root.attributes]
    .filter(attr => /^(class|lang|dir|data-[\w-]+)$/.test(attr.name))
    .map(attr => ' ' + attr.name + '="' + attr.value.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;') + '"').join('');
  const svg = '<svg xmlns="' + SVG + '" width="' + width + '" height="' + height + '"' + attrs + '>'
    + '<foreignObject x="0" y="0" width="' + width + '" height="' + height + '">'
    + (xml.includes(XHTML) ? xml : xml.replace('<html', '<html xmlns="' + XHTML + '"'))
    + '</foreignObject></svg>';
  return paint(svg, width, height, Math.min(1, maxWidth / width), quality);
}

// A JPEG data URL of the visible part of the page, or null. `exclude`: selectors left out
// of the picture (the window that asks for it).
export async function capture({ exclude = [], maxWidth = 1600, quality = 0.85, timeout = 8000 } = {}) {
  let timer;
  try {
    return await Promise.race([
      draw({ exclude, maxWidth, quality }),
      new Promise(resolve => { timer = setTimeout(() => resolve(null), timeout); }),
    ]);
  } catch {
    return null;
  } finally {
    clearTimeout(timer);
  }
}
