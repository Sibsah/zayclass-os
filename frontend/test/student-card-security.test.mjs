import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

function read(path) {
  return readFileSync(new URL(path, import.meta.url), "utf8");
}

const source = read("../src/student-card.ts");
const template = read("../../web/templates/web/tenant_student_card.html");

/** A token in a comment is a description, not a use. */
function code(value) {
  return value.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
}

const card = code(source);

test("the ID card consumes the canonical student portrait by read, not a copy", () => {
  assert.match(card, /has_photo:\s*record\.has_photo === true/);
  assert.match(card, /base \+ "\/students\/" \+ encodeURIComponent\(view\.student_id\) \+ "\/photo\?v="/);
  // The card shows an honest fallback when there is no portrait instead of an empty frame.
  assert.match(card, /photoEmpty\.hidden = view\.has_photo/);
});

test("the ID card never uploads its own portrait", () => {
  // There is no card-specific photo form, input or multipart POST left anywhere in the module.
  assert.equal(card.includes("data-card-photo-form"), false);
  assert.equal(card.includes("data-card-photo-input"), false);
  assert.equal(card.includes("photoForm"), false);
  assert.equal(/sensitiveFetch\([^;]*\/photo"/.test(card), false);
  assert.equal(card.includes("formData"), false);
});

test("the card template points to the student profile for the portrait", () => {
  assert.match(template, /data-card-photo-note/);
  assert.match(template, /href="\/app\/people\/students\/"/);
  assert.equal(template.includes("data-card-photo-form"), false);
  assert.equal(template.includes("data-card-photo-input"), false);
});
