import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const script = path.join(root, "incog.py");

describe("local PC setup script", () => {
  it("installs Node from nodejs.org when needed, then npm ci and npm start", () => {
    const text = readFileSync(script, "utf8");
    assert.match(text, /nodejs\.org\/dist/);
    assert.match(text, /\[npm, "ci"\]/);
    assert.match(text, /\[npm, "start"\]/);
    assert.match(text, /HOST/);
    assert.match(text, /127\.0\.0\.1/);
  });

  it("prints help and compiles", () => {
    const help = spawnSync("python3", [script, "--help"], {
      encoding: "utf8",
      cwd: root,
    });
    if (help.error && help.error.code === "ENOENT") {
      return;
    }
    assert.equal(help.status, 0);
    assert.match(help.stdout, /python incog\.py/);
    const compile = spawnSync("python3", ["-m", "py_compile", script], {
      encoding: "utf8",
      cwd: root,
    });
    assert.equal(compile.status, 0, compile.stderr);
  });
});
