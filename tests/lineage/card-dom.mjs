// A small element tree for the appointment card of «Pacientes de hoy»: the
// queue fixture's document has no parser, and this repo has no jsdom. It
// parses the markup the module writes (tags, class and data attributes; text
// is kept only as part of an element's markup) into nodes with the handful
// of methods the card uses: children, querySelector, closest, insertBefore,
// remove, contains, focus, innerHTML/outerHTML and listeners.
const VOID = new Set(['img', 'input', 'br', 'hr', 'source', 'meta', 'link', 'col', 'wbr']);
const TAG = /<(\/?)([a-zA-Z][a-zA-Z0-9-]*)((?:[^>"']|"[^"]*"|'[^']*')*)>/g;

function attrsOf(text) {
  const attrs = new Map();
  for (const m of text.matchAll(/([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s"'>]+))?/g)) {
    attrs.set(m[1].toLowerCase(), m[2] ? m[2].replace(/^["']|["']$/g, '') : '');
  }
  return attrs;
}

export function cardDom(doc) {
  const body = element(doc, 'body', new Map(), '<body>', '</body>');
  body.connected = true;
  return body;
}

function element(doc, tag, attrs, open, close) {
  const listeners = new Map();
  const node = {
    tag, attrs, open, close, inner: '', children: [], parent: null, connected: false, doc,
    get className() { return attrs.get('class') || ''; },
    set className(v) { attrs.set('class', String(v)); this.open = '<' + tag + ' class="' + v + '">'; },
    classList: { contains: c => (attrs.get('class') || '').split(/\s+/).includes(c) },
    getAttribute(name) { return attrs.has(name) ? attrs.get(name) : null; },
    setAttribute(name, value) { attrs.set(name, String(value)); },
    hasAttribute(name) { return attrs.has(name); },
    get isConnected() { let n = this; while (n) { if (n.connected) return true; n = n.parent; } return false; },
    get firstChild() { return this.children[0] || null; },
    get textContent() { return this.inner.replace(/<[^>]*>/g, ''); },
    set textContent(v) { this.inner = String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;'); this.children = []; },
    get innerHTML() { return this.children.length ? this.children.map(c => c.outerHTML).join('') : this.inner; },
    set innerHTML(html) {
      for (const c of this.children) c.parent = null;
      this.inner = String(html);
      this.children = parse(doc, this.inner);
      for (const c of this.children) c.parent = this;
    },
    get outerHTML() { return this.open + this.innerHTML + this.close; },
    set outerHTML(html) {
      const parent = this.parent;
      if (!parent) return;
      const fresh = parse(doc, String(html));
      const at = parent.children.indexOf(this);
      parent.children.splice(at, 1, ...fresh);
      for (const c of fresh) c.parent = parent;
      this.parent = null;
    },
    matches(sel) { return matches(this, sel); },
    closest(sel) { let n = this; while (n && n.attrs) { if (matches(n, sel)) return n; n = n.parent; } return null; },
    querySelector(sel) { return all(this).find(n => matches(n, sel)) || null; },
    querySelectorAll(sel) { return all(this).filter(n => matches(n, sel)); },
    contains(other) { let n = other; while (n) { if (n === this) return true; n = n.parent; } return false; },
    appendChild(child) { return this.insertBefore(child, null); },
    insertBefore(child, ref) {
      if (child.parent) {
        child.parent.children.splice(child.parent.children.indexOf(child), 1);
        // Moving a node takes it out of the tree for a moment: like a browser,
        // it loses focus.
        if (doc.activeElement && child.contains(doc.activeElement)) doc.activeElement = doc.body;
      }
      const at = ref ? this.children.indexOf(ref) : -1;
      if (at < 0) this.children.push(child); else this.children.splice(at, 0, child);
      child.parent = this;
      return child;
    },
    remove() {
      if (!this.parent) return;
      if (doc.activeElement && this.contains(doc.activeElement)) doc.activeElement = doc.body;
      this.parent.children.splice(this.parent.children.indexOf(this), 1);
      this.parent = null;
    },
    focus() { if (this.isConnected) doc.activeElement = this; },
    addEventListener(type, fn) { if (!listeners.has(type)) listeners.set(type, new Set()); listeners.get(type).add(fn); },
    removeEventListener(type, fn) { listeners.get(type)?.delete(fn); },
    emit(type, event) { for (const fn of [...listeners.get(type) || []]) fn(event); },
    disabled: false
  };
  return node;
}

function all(root) {
  const out = [];
  const walk = n => { for (const c of n.children) { out.push(c); walk(c); } };
  walk(root);
  return out;
}

function matches(node, sel) {
  return sel.split(',').some(part => {
    const s = part.trim();
    let m = /^\.([-\w]+)$/.exec(s);
    if (m) return node.classList.contains(m[1]);
    m = /^\[([-\w]+)(?:="([^"]*)")?\]$/.exec(s);
    if (m) return node.attrs.has(m[1]) && (m[2] === undefined || node.attrs.get(m[1]) === m[2]);
    m = /^([a-z]+)$/.exec(s);
    if (m) return node.tag === m[1];
    throw new Error('card-dom: unsupported selector ' + s);
  });
}

function parse(doc, html) {
  const roots = [];
  const stack = [];
  let m;
  TAG.lastIndex = 0;
  while ((m = TAG.exec(html))) {
    const [whole, closing, rawTag, rest] = m;
    const tag = rawTag.toLowerCase();
    if (closing) {
      const top = stack.pop();
      if (!top || top.node.tag !== tag) throw new Error('card-dom: unbalanced </' + tag + '>');
      top.node.inner = html.slice(top.start, m.index);
      top.node.close = whole;
      continue;
    }
    const node = element(doc, tag, attrsOf(rest), whole, VOID.has(tag) || rest.trim().endsWith('/') ? '' : '</' + tag + '>');
    const parent = stack.at(-1);
    if (parent) { parent.node.children.push(node); node.parent = parent.node; } else roots.push(node);
    if (!(VOID.has(tag) || rest.trim().endsWith('/'))) stack.push({ node, start: m.index + whole.length });
  }
  if (stack.length) throw new Error('card-dom: unclosed <' + stack.at(-1).node.tag + '>');
  return roots;
}

// Gives the queue fixture's document a real card: createElement parses,
// body holds what the module appends, and the attendance box of the open
// card is found by the module's document-level lookup.
export function installCardDom(f) {
  const body = cardDom(f.doc);
  const baseQuery = f.doc.querySelector.bind(f.doc);
  Object.assign(body.classList, { add() {}, remove() {} });
  f.doc.body = body;
  f.doc.activeElement = body;
  f.doc.createElement = tag => element(f.doc, String(tag).toLowerCase(), new Map(), '<' + tag + '>', '</' + tag + '>');
  f.doc.querySelector = sel => (sel.startsWith('[') ? body.querySelector(sel) : null) || baseQuery(sel);
  return {
    body,
    card: () => body.querySelector('.solmod'),
    part: key => body.querySelector('.solmod')?.querySelector('.' + key) || null,
    click(target) { const back = body.querySelector('.solmod-back'); back.emit('click', { target, preventDefault() {} }); }
  };
}
