import assert from "node:assert/strict";
import { test } from "node:test";

import {
  LOGO_MAX_EDGE,
  isUploadableAsIs,
  scaledSize,
} from "../../web/static/web/js/logo.js";

test("an image already inside the bound is returned unchanged", () => {
  assert.deepEqual(scaledSize(512, 256), { width: 512, height: 256 });
  assert.deepEqual(scaledSize(LOGO_MAX_EDGE, LOGO_MAX_EDGE), {
    width: LOGO_MAX_EDGE,
    height: LOGO_MAX_EDGE,
  });
});

test("a phone photo is scaled to the bound with its aspect ratio preserved", () => {
  assert.deepEqual(scaledSize(4000, 3000), { width: 1024, height: 768 });
  assert.deepEqual(scaledSize(3000, 4000), { width: 768, height: 1024 });
});

test("a portrait or landscape image never exceeds the longest edge", () => {
  for (const [width, height] of [
    [8000, 100],
    [100, 8000],
    [2048, 2048],
  ]) {
    const target = scaledSize(width, height);
    assert.ok(Math.max(target.width, target.height) <= LOGO_MAX_EDGE);
    assert.ok(target.width >= 1 && target.height >= 1);
  }
});

test("a dimension that cannot be decoded becomes a safe 1x1 target", () => {
  assert.deepEqual(scaledSize(0, 0), { width: 1, height: 1 });
  assert.deepEqual(scaledSize(Number.NaN, 100), { width: 1, height: 1 });
});

test("only an allowed type under the byte bound is uploadable as-is", () => {
  const png = new File([new Uint8Array(10)], "a.png", { type: "image/png" });
  const svg = new File(["<svg/>"], "a.svg", { type: "image/svg+xml" });
  const huge = new File([new Uint8Array(3 * 1024 * 1024)], "b.png", { type: "image/png" });
  assert.equal(isUploadableAsIs(png), true);
  assert.equal(isUploadableAsIs(svg), false);
  assert.equal(isUploadableAsIs(huge), false);
});
