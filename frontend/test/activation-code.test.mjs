import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ACTIVATION_CODE_ALPHABET,
  ACTIVATION_CODE_LENGTH,
  cleanActivationCode,
  formatActivationCode,
  isActivationCodeValid,
  readActivationCode,
} from "../../web/static/web/js/activation-code.js";

const VALID = "ABCD-EFGH-JKLM-NPQR-2345";

test("the alphabet omits the confusable glyphs the server also omits", () => {
  for (const confusable of ["I", "O", "0", "1"]) {
    assert.equal(ACTIVATION_CODE_ALPHABET.includes(confusable), false, confusable);
  }
  assert.equal(ACTIVATION_CODE_ALPHABET.length, 32);
});

test("separators and case are accepted without changing the significant characters", () => {
  assert.equal(cleanActivationCode("abcd efgh-jklm npqr 2345"), "ABCDEFGHJKLMNPQR2345");
  assert.equal(cleanActivationCode(VALID), "ABCDEFGHJKLMNPQR2345");
  assert.equal(cleanActivationCode("  abcd\tefgh\njklm npqr 2345 "), "ABCDEFGHJKLMNPQR2345");
  assert.equal(cleanActivationCode(VALID).length, ACTIVATION_CODE_LENGTH);
});

test("a complete code is canonicalised into five groups of four", () => {
  const parsed = readActivationCode(VALID.toLowerCase());
  assert.equal(parsed.valid, true);
  assert.equal(parsed.cleaned, "ABCDEFGHJKLMNPQR2345");
  assert.equal(parsed.canonical, VALID);
  assert.equal(formatActivationCode("ABCDEFGHJKLMNPQR2345"), VALID);
});

test("a code that is short, long or contains a disallowed character is refused", () => {
  assert.equal(readActivationCode("ABCD-EFGH-JKLM-NPQR-234").valid, false);
  assert.equal(readActivationCode("ABCD-EFGH-JKLM-NPQR-23456").valid, false);
  assert.equal(readActivationCode("").valid, false);
  assert.equal(readActivationCode("ABCD-EFGH-JKLM-NPQR-234I").valid, false);
  assert.equal(readActivationCode("ABCD-EFGH-JKLM-NPQR-2340").valid, false);
  assert.equal(readActivationCode("ABCD-EFGH-JKLM-NPQR-234!").valid, false);
  assert.equal(formatActivationCode("too-short"), "");
  assert.equal(isActivationCodeValid("ABCDEFGHJKLMNPQR2345"), true);
});
