import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("free hosting", () => {
  it("documents GitHub Codespaces as the GitHub path and rejects GitHub Pages", () => {
    const readme = readFileSync(path.join(root, "README.md"), "utf8");
    const devcontainer = readFileSync(
      path.join(root, ".devcontainer/devcontainer.json"),
      "utf8",
    );
    assert.match(readme, /codespaces\.new\/Z3PH1RUS\/Incog/);
    assert.match(readme, /GitHub Pages \(`\*\.github\.io`\) cannot host Incog/);
    assert.match(devcontainer, /javascript-node:22/);
    assert.match(devcontainer, /"forwardPorts": \[3000\]/);
  });

  it("still documents Render Node as an always-on free option", () => {
    const readme = readFileSync(path.join(root, "README.md"), "utf8");
    const blueprint = readFileSync(path.join(root, "render.yaml"), "utf8");
    assert.match(readme, /render\.com\/deploy\?repo=https:\/\/github\.com\/Z3PH1RUS\/Incog/);
    assert.match(blueprint, /runtime: node/);
    assert.match(blueprint, /plan: free/);
    assert.match(blueprint, /startCommand: npm start/);
  });

  it("still documents Docker app_port 3000 for paid Hugging Face Spaces", () => {
    const space = readFileSync(path.join(root, "huggingface/README.md"), "utf8");
    assert.match(space, /^sdk: docker/m);
    assert.match(space, /^app_port: 3000/m);
    assert.match(space, /require a paid Hugging Face plan/);
  });
});
