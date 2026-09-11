import assert from "node:assert/strict";
import { test } from "node:test";

import {
  errorCode,
  loginFailureMessage,
  securityFailureMessage,
} from "../../web/static/web/js/errors.js";

test("loginFailureMessage is uniform and never echoes the submitted credentials", () => {
  assert.equal(loginFailureMessage(401, null), "Email or password is incorrect.");
  assert.equal(loginFailureMessage(403, null), "This account cannot sign in on this address.");
  assert.equal(loginFailureMessage(422, null), "Check the details you entered and try again.");
  assert.equal(loginFailureMessage(429, "7"), "Too many attempts. Try again in 7 seconds.");
  assert.equal(loginFailureMessage(418, null), "We could not sign you in. Please try again.");
});

test("errorCode only reads a string code off an object body", () => {
  assert.equal(errorCode({ code: "step_up_required" }), "step_up_required");
  assert.equal(errorCode({ code: 3 }), "");
  assert.equal(errorCode(null), "");
  assert.equal(errorCode("step_up_required"), "");
});

test("securityFailureMessage maps step-up, reauth and enrolment states", () => {
  assert.match(securityFailureMessage(429, "", "fallback"), /Too many attempts/);
  assert.match(securityFailureMessage(403, "", "fallback"), /current authentication code/);
  assert.match(securityFailureMessage(403, "step_up_required", "fallback"), /current authentication code/);
  assert.match(securityFailureMessage(400, "reauth_required", "fallback"), /password was not accepted/);
  assert.match(securityFailureMessage(409, "", "fallback"), /No two-factor factor/);
  assert.equal(securityFailureMessage(500, "", "fallback"), "fallback");
});
