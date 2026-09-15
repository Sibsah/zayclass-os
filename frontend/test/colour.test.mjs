import assert from "node:assert/strict";
import { test } from "node:test";

import {
  channelsFromInputs,
  clampChannel,
  contrastRatio,
  contrastWarning,
  fromCanonicalColour,
  parseChannel,
  toCanonicalColour,
} from "../../web/static/web/js/colour.js";

const TEAL = { r: 15, g: 118, b: 110 };
const INK = { r: 16, g: 32, b: 31 };

test("channels convert to the lowercase canonical form the API stores", () => {
  assert.equal(toCanonicalColour(TEAL), "#0f766e");
  assert.equal(toCanonicalColour(INK), "#10201f");
  assert.equal(toCanonicalColour({ r: 0, g: 0, b: 0 }), "#000000");
  assert.equal(toCanonicalColour({ r: 255, g: 255, b: 255 }), "#ffffff");
});

test("the 0 and 255 boundaries are kept exactly and nothing clamps silently in range", () => {
  assert.equal(toCanonicalColour({ r: 0, g: 255, b: 128 }), "#00ff80");
  assert.equal(clampChannel(0), 0);
  assert.equal(clampChannel(255), 255);
  assert.equal(clampChannel(-5), 0);
  assert.equal(clampChannel(300), 255);
});

test("a canonical value round-trips without loss, case-insensitively", () => {
  assert.deepEqual(fromCanonicalColour("#0F766E"), TEAL);
  assert.deepEqual(fromCanonicalColour("#10201f"), INK);
  for (const channels of [TEAL, INK, { r: 0, g: 0, b: 0 }, { r: 255, g: 255, b: 255 }]) {
    assert.deepEqual(fromCanonicalColour(toCanonicalColour(channels)), channels);
  }
});

test("a value that is not a six-digit hex colour is refused", () => {
  assert.equal(fromCanonicalColour("#fff"), null);
  assert.equal(fromCanonicalColour("0f766e"), null);
  assert.equal(fromCanonicalColour("#12345"), null);
  assert.equal(fromCanonicalColour("#gggggg"), null);
  assert.equal(fromCanonicalColour(""), null);
});

test("a channel field accepts a whole number in range and refuses everything else", () => {
  assert.equal(parseChannel("0"), 0);
  assert.equal(parseChannel("255"), 255);
  assert.equal(parseChannel(" 12 "), 12);
  assert.equal(parseChannel("256"), null);
  assert.equal(parseChannel("-1"), null);
  assert.equal(parseChannel("1.5"), null);
  assert.equal(parseChannel(""), null);
  assert.equal(parseChannel("abc"), null);
  assert.equal(parseChannel("0x10"), null);
});

test("channels are only read when all three fields are complete and valid", () => {
  assert.deepEqual(channelsFromInputs("15", "118", "110"), TEAL);
  assert.equal(channelsFromInputs("15", "118", ""), null);
  assert.equal(channelsFromInputs("15", "300", "110"), null);
  assert.equal(channelsFromInputs("15", "x", "110"), null);
});

test("contrast is measured and a close pair is warned about without altering it", () => {
  assert.equal(contrastRatio({ r: 0, g: 0, b: 0 }, { r: 0, g: 0, b: 0 }), 1);
  assert.equal(Math.round(contrastRatio({ r: 0, g: 0, b: 0 }, { r: 255, g: 255, b: 255 })), 21);
  assert.notEqual(contrastWarning(TEAL, { r: 15, g: 118, b: 111 }), "");
  assert.equal(contrastWarning({ r: 0, g: 0, b: 0 }, { r: 255, g: 255, b: 255 }), "");
  const warning = contrastWarning(TEAL, { r: 15, g: 118, b: 111 });
  assert.match(warning, /kept|current choice/i);
});
