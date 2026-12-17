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
    assert.match(text, /find_node_npm/);
    assert.match(text, /Program Files.*nodejs/);
    assert.match(text, /shutil\.which\("node"\)/);
    assert.match(text, /npm_cmd\(npm, \["ci"\]/);
    assert.match(text, /npm-cli\.js/);
    assert.match(text, /npm_cmd\(npm, \["start"\]/);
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
    const updater = readFileSync(path.join(root, "UPDATE.pyw"), "utf8");
    assert.match(updater, /incog\.update_main/);
    assert.doesNotMatch(updater, /winget|Git\.Git/);
    assert.match(launcher, /def update_main/);
    assert.match(launcher, /ensure_git_repo/);
  });

  it("RUN hides the console and uses a tray icon with Launch and Close", () => {
    const launcher = readFileSync(script, "utf8");
    const run = readFileSync(path.join(root, "RUN.pyw"), "utf8");
    assert.match(run, /tray/);
    assert.match(launcher, /CREATE_NO_WINDOW/);
    assert.match(launcher, /def start_hidden/);
    assert.match(launcher, /def run_windows_tray/);
    assert.match(launcher, /Shell_NotifyIconW/);
    assert.match(launcher, /"Launch"/);
    assert.match(launcher, /"Update"/);
    assert.match(launcher, /"Close"/);
    assert.match(launcher, /def update_from_github/);
    assert.match(launcher, /github\.com\/Z3PH1RUS\/Incog/);
    assert.match(launcher, /reset", "--hard"/);
    assert.match(launcher, /favicon\.png/);
    assert.match(launcher, /taskkill/);
    assert.match(launcher, /def run_main[\s\S]*start_hidden/);
    assert.doesNotMatch(launcher, /def run_main[\s\S]*ensure_git/);
    assert.doesNotMatch(launcher, /def start_hidden[\s\S]*cmd", "\/c"/);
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
    for (const file of [
      script,
      path.join(root, "SETUP.pyw"),
      path.join(root, "RUN.pyw"),
      path.join(root, "UPDATE.pyw"),
    ]) {
      const compile = spawnSync("python3", ["-m", "py_compile", file], {
        encoding: "utf8",
        cwd: root,
      });
      assert.equal(compile.status, 0, compile.stderr);
    }
    const ico = spawnSync(
      "python3",
      [
        "-c",
        "import incog; d=incog.png_to_ico_bytes((incog.ROOT/'public'/'favicon.png').read_bytes()); assert d[:4]==b'\\x00\\x00\\x01\\x00', d[:4]",
      ],
      { encoding: "utf8", cwd: root },
    );
    assert.equal(ico.status, 0, ico.stderr);
    const update = spawnSync(
      "python3",
      [
        "-c",
        [
          "import subprocess, tempfile, incog",
          "from pathlib import Path",
          "br = subprocess.check_output(['git','rev-parse','--abbrev-ref','HEAD'], cwd=incog.ROOT, text=True).strip()",
          "if br == 'HEAD':",
          "    br = subprocess.check_output(['git','rev-parse','HEAD'], cwd=incog.ROOT, text=True).strip()",
          "tmp = Path(tempfile.mkdtemp(prefix='incog-upd-'))",
          "(tmp / 'keep-me.txt').write_text('stay')",
          "ok, changed, msg = incog.update_from_github(root=tmp, repo=str(incog.ROOT), branch=br)",
          "assert ok, msg",
          "assert changed, msg",
          "assert (tmp / 'package.json').is_file(), msg",
          "assert (tmp / 'server' / 'index.js').is_file(), msg",
          "assert (tmp / 'keep-me.txt').read_text() == 'stay'",
        ].join("\n"),
      ],
      { encoding: "utf8", cwd: root },
    );
    assert.equal(update.status, 0, update.stderr || update.stdout);
  });
});
