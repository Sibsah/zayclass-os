import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const controller = readFileSync(new URL("../src/onboarding.ts", import.meta.url), "utf8");
const codeModule = readFileSync(new URL("../src/activation-code.ts", import.meta.url), "utf8");
const template = readFileSync(
  new URL("../../web/templates/web/tenant_onboarding.html", import.meta.url),
  "utf8",
);

/** A token in a comment is a description, not a use. */
function code(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
}

const controllerCode = code(controller);

test("the activation code never reaches a URL, browser storage or the cookie jar", () => {
  for (const source of [controllerCode, code(codeModule)]) {
    for (const forbidden of [
      "localStorage",
      "sessionStorage",
      "document.cookie",
      "URLSearchParams",
      "location.search",
      "history.pushState",
      "history.replaceState",
    ]) {
      assert.equal(source.includes(forbidden), false, forbidden);
    }
  }
});

test("the request body carries the code and the input is cleared the moment it returns", () => {
  assert.match(controllerCode, /body:\s*\{\s*code\s*\}/);
  assert.match(controllerCode, /input\.value\s*=\s*""/);
  assert.match(controllerCode, /parsed\.cleaned/);
});

test("the wizard calls the committed organization endpoints and never sends a logo key", () => {
  assert.match(controllerCode, /sensitiveFetch\(activationUrl,\s*\{\s*method:\s*"POST"/);
  assert.match(controllerCode, /sensitiveFetch\(profileUrl,\s*\{\s*method:\s*"PATCH"/);
  assert.match(controllerCode, /sensitiveFetch\(brandingUrl,\s*\{\s*method:\s*"PUT"/);
  assert.match(controllerCode, /sensitiveFetch\(completeUrl,\s*\{\s*method:\s*"POST"/);
  // The logo travels only as a multipart field to the dedicated upload route: never a JSON body field,
  // never a storage key and never a query parameter, so the client cannot name an object.
  assert.match(controllerCode, /method:\s*"POST",\s*formData:\s*form/);
  assert.equal(controllerCode.includes("logo_key"), false);
});

test("a sensitive save confirms a current code before it retries, never weakening the step-up", () => {
  // Every configuration write runs through the wrapper, which prompts for a fresh code on the server's
  // 403 and retries once. The prompt posts to the committed step-up route; the API still authorizes.
  assert.match(controllerCode, /async function sensitiveFetch/);
  assert.match(controllerCode, /errorCode\(first\.data\)\s*!==\s*"step_up_required"/);
  assert.match(controllerCode, /await requestStepUp\(\)/);
  assert.match(controllerCode, /apiFetch\(stepUpUrl,\s*\{\s*method:\s*"POST"/);
  // A still-missing confirmation is reported as the step-up instruction, never as a permission denial.
  assert.match(controllerCode, /function saveFailureMessage/);
  assert.match(controllerCode, /errorCode\(result\.data\)\s*===\s*"step_up_required"/);
  assert.equal(/setAlert\(alertBox, onboardingFailureMessage\(result\.status/.test(controllerCode), false);
  assert.match(template, /data-stepup-panel/);
  assert.match(template, /id="zc-stepup-code"/);
  assert.match(template, /data-stepup-submit/);
});

test("no authorization decision is made from a permission codename or a role name", () => {
  assert.equal(controllerCode.includes("permission"), false);
  assert.equal(controllerCode.includes("hasRole"), false);
  assert.equal(controllerCode.includes("roleName"), false);
  assert.equal(controllerCode.includes("isOwner"), false);
});

test("the template exposes no editable slug, school id or tenant id", () => {
  for (const forbidden of ['name="slug"', 'name="school_id"', 'name="tenant_id"', "data-tenant"]) {
    assert.equal(template.includes(forbidden), false, forbidden);
  }
  assert.equal(template.includes("slug"), false);
});

test("the activation field opts out of autofill and the swatches are wired for live updates", () => {
  assert.match(template, /id="zc-activation-code"[^>]*autocomplete="off"/s);
  assert.match(template, /data-primary-swatch/);
  assert.match(template, /data-secondary-swatch/);
  assert.match(template, /data-colour-warning/);
  assert.match(controller, /style\.backgroundColor/);
});
