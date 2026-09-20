import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

const source = readFileSync(new URL("../src/people.ts", import.meta.url), "utf8");

/** A token in a comment is a description, not a use. */
function code(value) {
  return value.replace(/\/\*[\s\S]*?\*\//g, "").replace(/\/\/[^\n]*/g, "");
}

const people = code(source);

test("the student photo chooser accepts safe raster images only, never CSV", () => {
  assert.match(people, /PHOTO_TYPES:\s*readonly string\[\]\s*=\s*\[[^\]]*"image\/png"[^\]]*"image\/jpeg"[^\]]*"image\/webp"/);
  assert.match(people, /file\.accept\s*=\s*"image\/png,image\/jpeg,image\/webp"/);
  assert.equal(/file\.accept[^\n]*csv/.test(people), false);
  // A photo area that mentions CSV as an accepted type would re-merge the two workflows.
  assert.equal(/PHOTO_TYPES[\s\S]{0,200}csv/.test(people), false);
});

test("photo and CSV import remain separate workflows under separate labels", () => {
  assert.match(people, /"Upload photo"/);
  assert.match(people, /"Change photo"/);
  assert.match(people, /"Import students \(CSV\)"/);
  assert.match(people, /"zc-people-import"/);
  // The import is its own control carrying the CSV text and a reason, so it is never the photo path.
  assert.match(people, /csv_text/);
  assert.match(people, /section\("Import students \(CSV\)", children, "zc-people-import"\)/);
});

test("the portrait is a sensitive multipart upload, not a client-named object", () => {
  // The upload goes through the step-up-aware client and multipart form, so the server decodes and
  // re-encodes the bytes; the client never names a storage key or sends a JSON file body.
  assert.match(people, /sensitiveFetch\(url,\s*\{\s*method:\s*"POST",\s*formData\s*\}\)/);
  assert.equal(people.includes("object_key"), false);
  assert.equal(people.includes("storage_key"), false);
  assert.equal(people.includes("signed_url"), false);
});
