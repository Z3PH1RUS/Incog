import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");
const script = path.join(root, "incog.py");

describe("local PC setup script", () => {
  it("uses already-installed Node and does not download it", () => {
    const text = readFileSync(script, "utf8");
    assert.doesNotMatch(text, /nodejs\.org\/dist|http_download|install_portable_node/);
    assert.match(text, /shutil\.which\("node"\)/);
    assert.match(text, /npm_cmd\(npm, \["ci"\]/);
    assert.match(text, /npm_cmd\(npm, \["start"\]\)/);
    assert.match(text, /HOST/);
    assert.match(text, /127\.0\.0\.1/);
  });

  it("SETUP installs Git once; RUN only opens the browser and never touches Git", () => {
    const setup = readFileSync(path.join(root, "SETUP.pyw"), "utf8");
    const run = readFileSync(path.join(root, "RUN.pyw"), "utf8");
    const launcher = readFileSync(script, "utf8");
    assert.match(setup, /incog\.setup_main/);
    assert.match(run, /incog\.run_main/);
    assert.match(launcher, /def ensure_git/);
    assert.match(launcher, /setup_main[\s\S]*ensure_git\(\)/);
    assert.match(launcher, /already_running/);
    assert.doesNotMatch(run, /ensure_git|winget|Git\.Git|git clone/);
    assert.doesNotMatch(run, /npm ci|npm_ci/);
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
    assert.match(help.stdout, /already installed/);
    for (const file of [script, path.join(root, "SETUP.pyw"), path.join(root, "RUN.pyw")]) {
      const compile = spawnSync("python3", ["-m", "py_compile", file], {
        encoding: "utf8",
        cwd: root,
      });
      assert.equal(compile.status, 0, compile.stderr);
    }
  });
});
