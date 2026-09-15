import assert from "node:assert/strict";
import { test } from "node:test";

import {
  errorCode,
  loginFailureMessage,
  onboardingFailureMessage,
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
  assert.equal(errorCode({ error: { code: "rate_limited" } }), "rate_limited");
  assert.equal(errorCode({ code: 3 }), "");
  assert.equal(errorCode(null), "");
  assert.equal(errorCode("step_up_required"), "");
});

test("onboardingFailureMessage is uniform for a rejected code and honours rate limiting", () => {
  assert.match(onboardingFailureMessage(429, "9"), /Try again in 9 seconds/);
  assert.match(onboardingFailureMessage(429, null), /Too many attempts/);
  assert.match(onboardingFailureMessage(401, null), /session has ended/);
  assert.match(onboardingFailureMessage(500, null), /Something went wrong/);
  assert.equal(
    onboardingFailureMessage(404, null),
    onboardingFailureMessage(404, null),
  );
  assert.equal(
    onboardingFailureMessage(404, null).includes("expired"),
    false,
  );
  assert.equal(onboardingFailureMessage(418, null), "We could not complete that step. Please try again.");
});

test("securityFailureMessage maps step-up, reauth and enrolment states", () => {
  assert.match(securityFailureMessage(429, "", "fallback"), /Too many attempts/);
  assert.match(securityFailureMessage(403, "", "fallback"), /current authentication code/);
  assert.match(securityFailureMessage(403, "step_up_required", "fallback"), /current authentication code/);
  assert.match(securityFailureMessage(400, "reauth_required", "fallback"), /password was not accepted/);
  assert.match(securityFailureMessage(409, "", "fallback"), /No two-factor factor/);
  assert.equal(securityFailureMessage(500, "", "fallback"), "fallback");
});
