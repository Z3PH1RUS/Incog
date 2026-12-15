import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("free hosting", () => {
  it("points free deploys at Render Node, not paid Hugging Face Docker or Koyeb", () => {
    const readme = readFileSync(path.join(root, "README.md"), "utf8");
    const blueprint = readFileSync(path.join(root, "render.yaml"), "utf8");
    assert.match(readme, /render\.com\/deploy\?repo=https:\/\/github\.com\/Z3PH1RUS\/Incog/);
    assert.match(readme, /Runtime \*\*Node\*\*, instance \*\*Free\*\*/);
    assert.match(readme, /joining Mistral/);
    assert.match(readme, /Hugging Face \*\*PRO\*\*/);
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
