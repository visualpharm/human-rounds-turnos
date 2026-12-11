// The panel shell's empty state (window.sanaEmptyState) and load-retry line
// (window.sanaLoadRetry), run unmodified out of static/root/admin-shell.js:
// admin/base.html loads the shell before any screen, so a fixture's fake
// window gets the same two functions the browser has.
import { readFileSync } from "node:fs";
import vm from "node:vm";

const SHELL_JS = readFileSync(new URL("../../static/root/admin-shell.js", import.meta.url), "utf8");
const shell = { window: {}, document: {} };
vm.runInNewContext(SHELL_JS, shell);

export const sanaEmptyState = shell.window.sanaEmptyState;
export const sanaLoadRetry = shell.window.sanaLoadRetry;

// Puts both on a fixture's window (returns it).
export function installEmptyState(win) {
  win.sanaEmptyState = sanaEmptyState;
  win.sanaLoadRetry = sanaLoadRetry;
  return win;
}

// A fixture rendering of a template's `{{ empty_state(...) }}` calls
// (templates/admin/partials/empty.html): each t('key', 'fallback') becomes
// its fallback and the call becomes the shell's markup, which
// tests/admin-empty-one-source.test.mjs holds equal to the macro's. Only
// literal arguments are understood (strings, true/false, dicts); anything
// else throws, so a fixture never silently renders less than the page.
export function renderEmptyStateCalls(markup) {
  return markup.replace(/\{\{\s*empty_state\(([\s\S]*?)\)\s*\}\}/g, (_m, args) => {
    const js = args
      .replace(/\bt\(\s*'[^']*'\s*,\s*('([^']*)'|"([^"]*)")\s*\)/g, (_t, _q, a, b) => JSON.stringify(a ?? b))
      .replace(/"(?:[^"\\]|\\.)*"|'([^']*)'/g, (s, single) => (single === undefined ? s : JSON.stringify(single)));
    const parts = [];
    let depth = 0, inStr = false, start = 0;
    for (let i = 0; i < js.length; i += 1) {
      const c = js[i];
      if (inStr) { if (c === "\\") i += 1; else if (c === '"') inStr = false; continue; }
      if (c === '"') inStr = true;
      else if (c === "{") depth += 1;
      else if (c === "}") depth -= 1;
      else if (c === "," && depth === 0) { parts.push(js.slice(start, i)); start = i + 1; }
    }
    parts.push(js.slice(start));
    const o = { title: JSON.parse(parts[0].trim()) };
    for (const part of parts.slice(1)) {
      const kw = /^\s*([a-z_]+)\s*=\s*([\s\S]+)$/.exec(part);
      if (!kw) throw new Error("empty_state argument not understood: " + part);
      o[kw[1]] = JSON.parse(kw[2].trim());
    }
    return sanaEmptyState(o);
  });
}
