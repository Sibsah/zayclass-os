import assert from "node:assert/strict";
import { test } from "node:test";

import {
  DEFAULT_SECONDARY,
  brandContrastWarning,
  brandDraftFromApi,
  brandPayload,
  emptyBrandDraft,
  emptyProfileDraft,
  formatAddress,
  isOnboardingStep,
  landingPathForActivationState,
  profileDraftFromApi,
  profilePayload,
  profileReviewRows,
  stepAfter,
  stepBefore,
  stepFromActivationState,
  validateProfile,
} from "../../web/static/web/js/onboarding-model.js";

function validProfile() {
  return {
    ...emptyProfileDraft(),
    name: "Bright Horizon School",
    officialEmail: "office@example.com",
    officialPhone: "+234 800 000 0000",
    officialWebsite: "https://example.com",
    addressLine1: "1 Learning Way",
    addressLocality: "Lagos",
    addressCountryCode: "NG",
  };
}

test("the activation state decides where a returning school resumes", () => {
  assert.equal(stepFromActivationState({ onboarding: true }), "identity");
  assert.equal(stepFromActivationState({ can_redeem: true }), "activate");
  assert.equal(stepFromActivationState({ active: true, onboarding: true }), "finish");
  assert.equal(stepFromActivationState({}), "activate");
});

test("a non-active school lands in the wizard and an active one in the workspace", () => {
  const paths = { shellPath: "/app/", onboardingPath: "/onboarding" };
  assert.equal(landingPathForActivationState({ onboarding: true }, paths), "/onboarding");
  assert.equal(landingPathForActivationState({ can_redeem: true }, paths), "/onboarding");
  assert.equal(landingPathForActivationState({ active: false, onboarding: true }, paths), "/onboarding");
  assert.equal(landingPathForActivationState({ active: true }, paths), "/app/");
  assert.equal(landingPathForActivationState(null, paths), "/app/");
  assert.equal(landingPathForActivationState({}, paths), "/app/");
  assert.equal(landingPathForActivationState({ onboarding: true }, {}), "/onboarding");
  assert.equal(landingPathForActivationState({ active: true }, {}), "/");
});

test("the step helpers move within bounds and never step off either end", () => {
  assert.equal(stepAfter("activate"), "identity");
  assert.equal(stepBefore("identity"), "activate");
  assert.equal(stepBefore("activate"), "activate");
  assert.equal(stepAfter("finish"), "finish");
  assert.equal(isOnboardingStep("appearance"), true);
  assert.equal(isOnboardingStep("unknown"), false);
});

test("the school name is the only required field and is validated like the server does", () => {
  assert.equal(validateProfile(emptyProfileDraft()).name, "Enter the school's name.");
  assert.equal(validateProfile(validProfile()).name, undefined);
  const long = { ...emptyProfileDraft(), name: "x".repeat(256) };
  assert.equal(validateProfile(long).name, "The school name is too long.");
});

test("contact fields are optional but a bad value is reported before any request", () => {
  const badEmail = validateProfile({ ...validProfile(), officialEmail: "not-an-email" });
  assert.notEqual(badEmail.officialEmail, undefined);
  const badPhone = validateProfile({ ...validProfile(), officialPhone: "call me" });
  assert.notEqual(badPhone.officialPhone, undefined);
  const longPhone = validateProfile({ ...validProfile(), officialPhone: "1".repeat(33) });
  assert.notEqual(longPhone.officialPhone, undefined);
  const badSite = validateProfile({ ...validProfile(), officialWebsite: "/relative" });
  assert.notEqual(badSite.officialWebsite, undefined);
  const scheme = validateProfile({ ...validProfile(), officialWebsite: "javascript:alert(1)" });
  assert.notEqual(scheme.officialWebsite, undefined);
  const badCountry = validateProfile({ ...validProfile(), addressCountryCode: "NGA" });
  assert.notEqual(badCountry.addressCountryCode, undefined);
  assert.deepEqual(validateProfile(validProfile()), {});
});

test("the profile body never carries a slug or an identifier the server would refuse", () => {
  const payload = profilePayload(validProfile());
  assert.equal("slug" in payload, false);
  assert.equal("id" in payload, false);
  assert.equal("school_id" in payload, false);
  assert.equal(payload.address_country_code, "NG");
});

test("the review rows come from a fixed allow-list with no internal identity", () => {
  const rows = profileReviewRows(validProfile());
  const text = JSON.stringify(rows);
  assert.match(text, /Bright Horizon School/);
  assert.equal(text.includes("slug"), false);
  assert.equal(text.includes("school_id"), false);
  const labels = rows.map((row) => row.label);
  assert.deepEqual(labels, [
    "School name",
    "Mission statement",
    "Official email",
    "Official phone",
    "Official website",
    "Address",
  ]);
  const blank = profileReviewRows(emptyProfileDraft());
  assert.equal(blank[1]?.value, "Not provided");
  assert.equal(formatAddress(emptyProfileDraft()), "Not provided");
});

test("the profile draft reads only the fields it names and ignores a slug or id on the wire", () => {
  const draft = profileDraftFromApi({
    name: "School A",
    slug: "a",
    id: "00000000-0000-0000-0000-000000000000",
    address_country_code: "ng",
  });
  assert.equal(draft.name, "School A");
  assert.equal(draft.addressCountryCode, "ng");
  assert.equal("slug" in draft, false);
  assert.equal("id" in draft, false);
});

test("the two colours are independent and one is never derived from the other", () => {
  const brand = emptyBrandDraft();
  assert.notDeepEqual(brand.primary, brand.secondary);
  const onlyPrimary = brandDraftFromApi({ primary_colour: "#112233" });
  assert.deepEqual(onlyPrimary.primary, { r: 17, g: 34, b: 51 });
  assert.deepEqual(onlyPrimary.secondary, DEFAULT_SECONDARY);
  const onlySecondary = brandDraftFromApi({ secondary_colour: "#ff0000" });
  assert.deepEqual(onlySecondary.secondary, { r: 255, g: 0, b: 0 });
});

test("the branding body is canonical and never includes a logo key", () => {
  const payload = brandPayload({ ...emptyBrandDraft(), motto: "  Learn and grow  " });
  assert.equal(payload.motto, "Learn and grow");
  assert.equal(payload.primary_colour, "#0f766e");
  assert.equal(payload.secondary_colour, "#10201f");
  assert.equal("logo_key" in payload, false);
});

test("the branding draft keeps an API colour exactly and a close pair is warned about", () => {
  const brand = brandDraftFromApi({ primary_colour: "#0F766E", secondary_colour: "#0F766F" });
  assert.deepEqual(brand.primary, { r: 15, g: 118, b: 110 });
  assert.deepEqual(brand.secondary, { r: 15, g: 118, b: 111 });
  assert.notEqual(brandContrastWarning(brand), "");
});
