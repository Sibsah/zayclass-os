import assert from "node:assert/strict";
import { test } from "node:test";

import {
  errorCode,
  loginFailureMessage,
  mutationFailureMessage,
  onboardingFailureMessage,
  stepUpFailureMessage,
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

test("stepUpFailureMessage treats a rejected confirmation as a wrong code, not a denial", () => {
  assert.match(stepUpFailureMessage(429), /Too many attempts/);
  assert.match(stepUpFailureMessage(401), /session has ended/);
  assert.match(stepUpFailureMessage(500), /Something went wrong/);
  assert.match(stepUpFailureMessage(403), /code was not accepted/);
  assert.equal(stepUpFailureMessage(403).includes("not permitted"), false);
});

test("mutationFailureMessage separates freshness, capability, validation and conflicts", () => {
  const stepUp = { error: { code: "step_up_required", message: "step_up_required" } };
  assert.match(mutationFailureMessage(403, stepUp, "fallback"), /confirm a current authenticator code/);

  // The kernel puts the reason in the message when the class's own code is generic.
  const verify = { error: { code: "forbidden", message: "mfa_verification_failed" } };
  assert.match(mutationFailureMessage(403, verify, "fallback"), /code was not accepted/);

  const reauth = { error: { code: "forbidden", message: "reauth_required" } };
  assert.match(mutationFailureMessage(403, reauth, "fallback"), /password was not accepted/);

  const unenrolled = { error: { code: "conflict", message: "mfa_not_enrolled" } };
  assert.match(mutationFailureMessage(409, unenrolled, "fallback"), /No two-factor factor/);

  // A real denial without a freshness token is the capability message, never the code prompt.
  const denied = { error: { code: "forbidden", message: "Not permitted" } };
  assert.match(mutationFailureMessage(403, denied, "fallback"), /not permitted to do that/);

  const validation = { error: { code: "bad_request", details: [{ loc: ["body", "name"], msg: "required" }] } };
  assert.match(mutationFailureMessage(422, validation, "fallback"), /body.name: required/);

  const conflict = { error: { code: "conflict", message: "a student with that admission number already exists" } };
  assert.match(mutationFailureMessage(409, conflict, "fallback"), /already exists/);

  // A method-not-allowed is a routing/contract failure, reported as ours rather than as the
  // operation's domain failure. It must never fall through to the caller's fallback.
  assert.match(
    mutationFailureMessage(405, { error: { code: "method_not_allowed" } }, "fallback"),
    /went wrong on our side/,
  );
  assert.equal(
    mutationFailureMessage(405, null, "fallback").includes("fallback"),
    false,
  );

  assert.equal(mutationFailureMessage(407, null, "fallback"), "fallback");
});
