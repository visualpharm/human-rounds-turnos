// Builds the Storybook catalog into a temporary directory and serves it on a loopback port, so a
// `*.browser.mjs` spec that needs rendered stories runs by itself in the frontend gate
// (scripts/run_frontend_tests.mjs). An explicit URL (a Storybook already running or deployed) wins:
//   ADMIN_COMBO_STORYBOOK_URL=http://127.0.0.1:7500 node tests/storybook/admin-combo.browser.mjs
import { execFileSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png",
  ".woff2": "font/woff2", ".webp": "image/webp", ".jpg": "image/jpeg",
};

// node_modules is looked up from the checkout upwards: a git worktree has none of its own.
function storybookBin() {
  for (let dir = ROOT; ; dir = path.dirname(dir)) {
    const bin = path.join(dir, "node_modules", ".bin", "storybook");
    if (existsSync(bin)) return bin;
    if (dir === path.dirname(dir)) throw new Error("node_modules/.bin/storybook not found (npm ci)");
  }
}

export async function storybookUrl(envName) {
  if (process.env[envName]) return { url: process.env[envName], close: async () => {} };
  const out = mkdtempSync(path.join(tmpdir(), "storybook-static-"));
  execFileSync(storybookBin(), ["build", "-o", out, "--quiet", "--disable-telemetry"], {
    cwd: ROOT, stdio: ["ignore", "ignore", "inherit"], timeout: 5 * 60 * 1000,
    env: { ...process.env, STORYBOOK_DISABLE_TELEMETRY: "1" },
  });
  const server = createServer((req, res) => {
    let rel;
    try { rel = decodeURIComponent(new URL(req.url, "http://x").pathname); } catch { res.writeHead(400).end(); return; }
    let file = path.join(out, rel);
    if (file !== out && !file.startsWith(out + path.sep)) { res.writeHead(403).end(); return; }
    if (existsSync(file) && statSync(file).isDirectory()) file = path.join(file, "index.html");
    if (!existsSync(file)) { res.writeHead(404).end(); return; }
    res.writeHead(200, { "content-type": TYPES[path.extname(file)] || "application/octet-stream" });
    res.end(readFileSync(file));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const close = async () => { server.close(); rmSync(out, { recursive: true, force: true }); };
  // a failure before the caller's own `finally` must not leave the build or keep the process alive
  process.once("exit", () => rmSync(out, { recursive: true, force: true }));
  server.unref();
  return { url: `http://127.0.0.1:${server.address().port}`, close };
}
