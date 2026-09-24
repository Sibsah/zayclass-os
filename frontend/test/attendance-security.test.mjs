import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

function read(path) {
  return readFileSync(new URL(path, import.meta.url), "utf8");
}

const source = read("../src/attendance.ts");
const model = read("../src/attendance-model.ts");
const template = read("../../web/templates/web/tenant_attendance.html");

/** A token in a comment is a description, not a use. */
function code(value) {
  return value.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
}

const attendance = code(source);

test("a scan sends the card code and nothing authoritative", () => {
  // The scan body carries the card's code only: not a student id, not a timestamp, not a school id.
  assert.match(attendance, /base \+ "\/scan",\s*\{\s*method:\s*"POST",\s*body:\s*\{\s*card_public_id:\s*value\s*\}/);
  assert.equal(/\/scan"[\s\S]{0,120}student_id/.test(attendance), false);
  assert.equal(/\/scan"[\s\S]{0,160}Date\(/.test(attendance), false);
  assert.equal(/\/scan"[\s\S]{0,160}school_id/.test(attendance), false);
});

test("the scanner confirmation has no place to hold a student identifier", () => {
  // The model reader never reads a student id from the scan response, so the page cannot display one.
  assert.equal(/readScanConfirmation[\s\S]{0,400}student_id/.test(code(model)), false);
  assert.match(code(model), /if \(record === null \|\| typeof record\.full_name !== "string"/);
});

test("correction and closure go through the step-up-aware client", () => {
  assert.match(attendance, /sensitive\.sensitiveFetch\(\s*base \+ "\/records\/" \+ encodeURIComponent\(recordId\) \+ "\/correct"/);
  assert.match(attendance, /sensitive\.sensitiveFetch\(base \+ "\/register\/close"/);
  // Correcting preserves history server-side; the client never rewrites a record in place.
  assert.match(attendance, /reason:\s*reason\.trim\(\)/);
});

test("the client never fakes authority or trust from the DOM", () => {
  // No hidden-then-shown control is treated as authorization; a refusal is always the server's.
  // No local permission model: the module holds no permissions list and no `can(...)` gate, so a
  // refusal can only come from the server, never from a client-side decision.
  assert.equal(/allowed\s*=\s*true/.test(attendance), false);
  assert.equal(/config\.permissions|permissions\.includes|hasPermission|\bcan\(/.test(attendance), false);
  // The client does not read the camera's own clock as the recorded time.
  assert.equal(/toISOString/.test(attendance), false);
});

test("the attendance template names no product and offers a manual fallback", () => {
  assert.equal(template.includes("ZayClass"), false);
  // A camera-less device can still work the register, so the code entry is always present.
  assert.match(template, /data-scan-code/);
  assert.match(template, /data-reg-rows/);
});

test("a restricted row is shown safely and never offered a marking control", () => {
  // The student stays visible behind a reason-free indicator, and the client does not render a
  // Mark/Correct control the server would refuse. Restriction detail never reaches this surface.
  assert.match(attendance, /row\.restricted/);
  assert.match(attendance, /textContent = "Restricted"/);
  assert.match(attendance, /actions\.textContent = "Unavailable"/);
  assert.equal(/restriction_reason|restriction_state/.test(attendance), false);
});

test("a not-started day is never displayed as open", () => {
  assert.match(attendance, /not_started/);
  assert.match(attendance, /"Not started"/);
});
