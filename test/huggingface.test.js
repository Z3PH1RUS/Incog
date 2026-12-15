import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";
import { fileURLToPath } from "node:url";

const root = path.join(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("Hugging Face Docker Space", () => {
  it("declares Docker SDK and app_port 3000 so the proxy is reachable", () => {
    const readme = readFileSync(path.join(root, "README.md"), "utf8");
    const space = readFileSync(path.join(root, "huggingface/README.md"), "utf8");
    for (const text of [readme, space]) {
      assert.match(text, /^---[\s\S]*^sdk: docker/m);
      assert.match(text, /^app_port: 3000/m);
    }
  });
});
