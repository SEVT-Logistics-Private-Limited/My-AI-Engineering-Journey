// Render every Mermaid diagram in the repository's Markdown and fail on any that would not draw on GitHub.
// Each ```mermaid block is rendered to SVG with Mermaid 11 (the library GitHub uses) in headless Chromium,
// so syntax errors and unknown shapes are caught before they reach a reader as a red error box.
//
//   (cd .github/scripts && npm ci && npx playwright install chromium-headless-shell)
//   node .github/scripts/check_mermaid.js
// Versions are pinned in package.json and verified against package-lock.json by `npm ci`.
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const ROOT = path.resolve(__dirname, "../..");
const SKIP = new Set([".git", "node_modules", ".venv", "venv", "runs"]);

function* markdownFiles(dir) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (SKIP.has(entry.name)) continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) yield* markdownFiles(full);
    else if (entry.name.endsWith(".md")) yield full;
  }
}

function diagrams(file) {
  const found = [];
  const lines = fs.readFileSync(file, "utf8").split("\n");
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].trim() !== "```mermaid") continue;
    const start = i + 1;
    const body = [];
    while (++i < lines.length && lines[i].trim() !== "```") body.push(lines[i]);
    found.push({ file: path.relative(ROOT, file), line: start, code: body.join("\n") });
  }
  return found;
}

(async () => {
  const all = [...markdownFiles(ROOT)].flatMap(diagrams);
  const browser = await chromium.launch();
  const page = await browser.newPage();
  await page.setContent("<!doctype html><body></body>");
  await page.addScriptTag({ path: require.resolve("mermaid/dist/mermaid.min.js") });
  const errors = await page.evaluate(async (items) => {
    mermaid.initialize({ startOnLoad: false, securityLevel: "strict" });
    const out = [];
    for (const [k, d] of items.entries()) {
      try { await mermaid.render(`m${k}`, d.code); } catch (e) { out.push(`${d.file}:${d.line}: ${String(e.message || e).split("\n")[0]}`); }
    }
    return out;
  }, all);
  await browser.close();
  for (const e of errors) console.error(e);
  console.log(`${all.length} diagrams, ${errors.length} broken`);
  process.exit(errors.length ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
