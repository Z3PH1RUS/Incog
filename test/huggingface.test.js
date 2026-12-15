import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("free hosting", () => {
  it("points free deploys at Koyeb buildpack, not a paid Hugging Face Docker Space", () => {
    const readme = readFileSync(path.join(root, "README.md"), "utf8");
    assert.match(readme, /app\.koyeb\.com\/deploy/);
    assert.match(readme, /instance_type=free/);
    assert.match(readme, /builder=buildpack/);
    assert.match(readme, /Hugging Face \*\*Docker\*\* Spaces require a paid Hugging Face plan/);
  });

  it("still documents Docker app_port 3000 for paid Hugging Face Spaces", () => {
    const space = readFileSync(path.join(root, "huggingface/README.md"), "utf8");
    assert.match(space, /^sdk: docker/m);
    assert.match(space, /^app_port: 3000/m);
    assert.match(space, /require a paid Hugging Face plan/);
  });
});
