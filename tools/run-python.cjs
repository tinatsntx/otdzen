const fs = require("fs");
const path = require("path");
const { spawnSync } = require("child_process");

const repoRoot = path.resolve(__dirname, "..");
const args = process.argv.slice(2);

function candidatePaths() {
  const candidates = [];

  if (process.env.PYTHON) {
    candidates.push(process.env.PYTHON);
  }

  if (process.env.VIRTUAL_ENV) {
    candidates.push(
      path.join(
        process.env.VIRTUAL_ENV,
        process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
      ),
    );
  }

  candidates.push(
    path.join(
      repoRoot,
      ".venv",
      process.platform === "win32" ? "Scripts/python.exe" : "bin/python",
    ),
  );
  candidates.push(process.platform === "win32" ? "python" : "python3");
  candidates.push("python");

  return [...new Set(candidates)];
}

let lastError = null;

for (const candidate of candidatePaths()) {
  const hasSeparator = candidate.includes("/") || candidate.includes("\\");
  if (hasSeparator && !fs.existsSync(candidate)) {
    continue;
  }

  const result = spawnSync(candidate, args, {
    cwd: repoRoot,
    stdio: "inherit",
    shell: false,
  });

  if (!result.error) {
    process.exit(result.status ?? 0);
  }

  lastError = result.error;
}

console.error(
  `Unable to run Python. Checked PYTHON, VIRTUAL_ENV, local .venv, and system Python. ${lastError ? lastError.message : ""}`,
);
process.exit(1);
