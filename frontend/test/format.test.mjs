import assert from "node:assert/strict";
import { test } from "node:test";

import {
  formatWhen,
  initialOf,
  secondsUntil,
  sessionWarningMessage,
} from "../../web/static/web/js/format.js";

test("initialOf falls back to ? and upper-cases the first letter", () => {
  assert.equal(initialOf(undefined), "?");
  assert.equal(initialOf(""), "?");
  assert.equal(initialOf("   "), "?");
  assert.equal(initialOf("ada@example.test"), "A");
});

test("formatWhen returns unknown for missing or unparseable values", () => {
  assert.equal(formatWhen(undefined), "unknown");
  assert.equal(formatWhen(""), "unknown");
  assert.equal(formatWhen("not-a-date"), "unknown");
  assert.notEqual(formatWhen("2026-09-11T00:00:00Z"), "unknown");
});

test("secondsUntil is null for missing, past and unparseable instants", () => {
  const now = Date.parse("2026-09-11T00:00:00Z");
  assert.equal(secondsUntil(undefined, now), null);
  assert.equal(secondsUntil("not-a-date", now), null);
  assert.equal(secondsUntil("2026-09-10T23:59:00Z", now), null);
  assert.equal(secondsUntil("2026-09-11T00:01:00Z", now), 60);
});

test("sessionWarningMessage reports whole minutes, never zero", () => {
  assert.match(sessionWarningMessage(1), /about 1 minute/);
  assert.match(sessionWarningMessage(120), /about 2 minute/);
});
