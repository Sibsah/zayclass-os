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
  assert.match(people, /async function uploadStudentPhoto/);
  assert.match(
    people,
    /sensitiveFetch\(\s*ENROLLMENT[^;]*\/photo"[\s\S]{0,160}method:\s*"POST",\s*formData/,
  );
  assert.equal(people.includes("object_key"), false);
  assert.equal(people.includes("storage_key"), false);
  assert.equal(people.includes("signed_url"), false);
});

test("Add student offers an optional photo that reuses the one canonical upload", () => {
  assert.match(
    people,
    /name:\s*"photo",\s*label:\s*"Student photo \(optional\)",\s*kind:\s*"file",\s*accept:\s*"image\/png,image\/jpeg,image\/webp"/,
  );
  // Registration hands the chosen file to the same create-then-photo path, not a second uploader.
  assert.match(people, /return createStudent\(body, fileValue\(values, "photo"\)\)/);
  // The optional control never accepts CSV, so it cannot be used as a disguised bulk import.
  assert.equal(/name:\s*"photo"[\s\S]{0,120}csv/.test(people), false);
});

test("a created student survives a failed photo and is never deleted or duplicated", () => {
  // Creation and the portrait are separate writes: the student is read back, kept, and the profile's
  // own photo control is opened on that same record for a retry.
  assert.match(people, /created = readStudent\(result\.data\)/);
  assert.match(people, /state\.photoStudent = created/);
  assert.match(people, /was created, but the photo could not be uploaded/);
  // No delete of a student anywhere, and no second create on the retry path.
  assert.equal(/students[^;]{0,120}method:\s*"DELETE"/.test(people), false);
  assert.match(people, /async function uploadStudentPhoto\(student: Student, file: File\)/);
});
