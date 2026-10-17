import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const rootPath = fileURLToPath(new URL("../", import.meta.url));
const excluded = new Set(["node_modules", "dist", ".astro", ".wrangler", "screenshots"]);
const files = [];
async function walk(directory) {
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    if (excluded.has(entry.name)) continue;
    const path = join(directory, entry.name);
    if (entry.isDirectory()) await walk(path);
    else files.push(path);
  }
}
await walk(rootPath);

const forbidden = [
  /-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----/,
  /\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}/,
  /\bgh[opsu]_[A-Za-z0-9]{30,}/,
  /\b(?:AKIA|ASIA)[A-Z0-9]{16}\b/,
  /\bpostgres(?:ql)?:\/\/[^:\s]+:[^@\s]+@/i,
  /\b(?:api[_-]?key|secret|password)\s*[:=]\s*["'][^"']{8,}["']/i,
];
for (const file of files) {
  const contents = await readFile(file, "utf8").catch(() => "");
  for (const pattern of forbidden) {
    assert.doesNotMatch(contents, pattern, relative(rootPath, file));
  }
}
console.log(`Sensitive-data scan: ${files.length} files passed.`);
