import assert from "node:assert/strict";
import { test } from "node:test";

import {
  claimPanel,
  claimStatusFromApi,
  emptyProgress,
} from "../../web/static/web/js/claim-model.js";

function status(overrides = {}) {
  return {
    schoolName: "School A",
    emailVerified: false,
    authenticated: false,
    mfaSatisfied: false,
    ...overrides,
  };
}

test("the status reader refuses anything that is not an object", () => {
  assert.equal(claimStatusFromApi(null), null);
  assert.equal(claimStatusFromApi("not-json"), null);
  assert.equal(claimStatusFromApi(42), null);
});

test("the status reader treats a missing or non-boolean field as not yet", () => {
  const parsed = claimStatusFromApi({
    school_name: "Bright Horizon",
    email_verified: "yes",
    authenticated: 1,
    mfa_satisfied: null,
  });
  assert.equal(parsed.schoolName, "Bright Horizon");
  assert.equal(parsed.emailVerified, false);
  assert.equal(parsed.authenticated, false);
  assert.equal(parsed.mfaSatisfied, false);
});

test("email control comes before any account work", () => {
  const progress = emptyProgress();
  assert.equal(claimPanel(status(), progress), "verify");
  assert.equal(
    claimPanel(status({ emailVerified: true, authenticated: true, mfaSatisfied: true }), progress),
    "accept",
  );
});

test("a satisfied second factor offers acceptance before anything else", () => {
  const progress = { ...emptyProgress(), branch: "new" };
  assert.equal(claimPanel(status({ emailVerified: true, mfaSatisfied: true }), progress), "accept");
});

test("a freshly enrolled account is offered the enrolment panel next", () => {
  const progress = { ...emptyProgress(), branch: "new", justEnrolled: true };
  assert.equal(claimPanel(status({ emailVerified: true }), progress), "enroll");
});

test("an authenticated account advances to the second factor", () => {
  const progress = { ...emptyProgress(), branch: "existing" };
  assert.equal(claimPanel(status({ emailVerified: true, authenticated: true }), progress), "mfa");
});

test("the chosen branch decides between creating and signing in", () => {
  assert.equal(claimPanel(status({ emailVerified: true }), emptyProgress()), "choose");
  assert.equal(
    claimPanel(status({ emailVerified: true }), { ...emptyProgress(), branch: "new" }),
    "new",
  );
  assert.equal(
    claimPanel(status({ emailVerified: true }), { ...emptyProgress(), branch: "existing" }),
    "existing",
  );
});

test("acceptance is terminal and cannot fall back to an earlier panel", () => {
  const progress = { ...emptyProgress(), accepted: true };
  assert.equal(claimPanel(status(), progress), "done");
});
