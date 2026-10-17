import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { extname, join } from "node:path";
import { fileURLToPath } from "node:url";

const siteRoot = new URL("../", import.meta.url);
const repoRoot = new URL("../../", import.meta.url);
const workspace = await readFile(new URL("pnpm-workspace.yaml", repoRoot), "utf8");
assert.match(workspace, /-\s*['"]!site['"]/, "site is excluded from the root workspace");
assert.equal(
  (await readFile(new URL("package.json", siteRoot), "utf8")).includes('"workspace:'),
  false,
  "site package has no workspace protocol dependencies",
);

const sourceFiles = [];
async function walk(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    if (["node_modules", "dist", ".astro"].includes(entry.name)) continue;
    const path = join(directory, entry.name);
    if (entry.isDirectory()) await walk(path);
    else if ([".ts", ".astro", ".js", ".mjs"].includes(extname(entry.name))) sourceFiles.push(path);
  }
}
await walk(fileURLToPath(siteRoot));
for (const file of sourceFiles) {
  const contents = await readFile(file, "utf8");
  assert.doesNotMatch(contents, /(?:from|import\()\s*["'][^"']*(?:apps\/web|packages\/)/, file);
  assert.doesNotMatch(contents, /@otdzen\//, file);
}

const packageJson = JSON.parse(await readFile(new URL("package.json", siteRoot), "utf8"));
assert.ok(Object.keys(packageJson.dependencies || {}).length <= 8, "at most eight production dependencies");
console.log(`Isolation: ${sourceFiles.length} source files passed.`);
