import assert from "node:assert/strict";
import { test } from "node:test";

import {
  armsByClass,
  can,
  classTeacherAssignmentLabel,
  formatDateRange,
  indexByName,
  liveOnly,
  lookupName,
  offeringLabel,
  personLabel,
  studentLabel,
  teacherAssignmentLabel,
  termsForSession,
} from "../../web/static/web/js/academics-model.js";

function term(overrides = {}) {
  return {
    id: "t1",
    session_id: "s1",
    name: "Term 1",
    order_index: 1,
    starts_on: "2026-09-01",
    ends_on: "2026-12-01",
    is_archived: false,
    ...overrides,
  };
}

function offering(overrides = {}) {
  return {
    id: "o1",
    subject_id: "sub1",
    class_id: "c1",
    arm_id: null,
    session_id: "s1",
    is_archived: false,
    ...overrides,
  };
}

test("retired configuration is dropped and live rows are kept", () => {
  const items = [
    { id: "a", is_archived: false },
    { id: "b", is_archived: true },
    { id: "c" },
  ];
  assert.deepEqual(
    liveOnly(items).map((item) => item.id),
    ["a", "c"],
  );
});

test("arms are grouped by class and an armless class is simply absent", () => {
  const grouped = armsByClass([
    { id: "a1", class_id: "c1", name: "A", is_archived: false },
    { id: "a2", class_id: "c1", name: "B", is_archived: false },
    { id: "a3", class_id: "c2", name: "A", is_archived: false },
  ]);
  assert.deepEqual(grouped["c1"].map((arm) => arm.id), ["a1", "a2"]);
  assert.deepEqual(grouped["c2"].map((arm) => arm.id), ["a3"]);
  assert.equal(grouped["c3"], undefined);
});

test("terms are narrowed to one session and ordered by the school's own index", () => {
  const terms = [
    term({ id: "t2", session_id: "s1", order_index: 2 }),
    term({ id: "t1", session_id: "s1", order_index: 1 }),
    term({ id: "t3", session_id: "s2", order_index: 1 }),
  ];
  assert.deepEqual(
    termsForSession(terms, "s1").map((item) => item.id),
    ["t1", "t2"],
  );
  assert.deepEqual(termsForSession(terms, null), []);
  assert.deepEqual(termsForSession(terms, undefined), []);
  assert.deepEqual(termsForSession(terms, "missing"), []);
});

test("can reads only a string codename out of the reported permissions", () => {
  assert.equal(can(["academics.view_structure"], "academics.view_structure"), true);
  assert.equal(can(["academics.view_structure"], "academics.manage_class"), false);
  assert.equal(can(null, "academics.manage_class"), false);
  assert.equal(can("academics.manage_class", "academics.manage_class"), false);
  assert.equal(can([1, "academics.manage_class"], "academics.manage_class"), true);
});

test("a date range states a missing end rather than printing a raw value", () => {
  assert.equal(formatDateRange("2026-09-01", "2026-12-01"), "1 Sep 2026 to 1 Dec 2026");
  assert.equal(formatDateRange("2026-09-01", "2026-09-01"), "1 Sep 2026");
  assert.equal(formatDateRange("2026-09-01", null), "From 1 Sep 2026");
  assert.equal(formatDateRange(null, "2026-09-01"), "Until 1 Sep 2026");
  assert.equal(formatDateRange(null, null), "Dates not set");
  assert.equal(formatDateRange("not-a-date", "2026-09-01"), "Until 1 Sep 2026");
});

test("a person label falls back rather than rendering blank or whitespace", () => {
  assert.equal(personLabel("Ada", "Okafor"), "Ada Okafor");
  assert.equal(personLabel("  Ada ", " Okafor "), "Ada Okafor");
  assert.equal(personLabel("", ""), "Unnamed");
  assert.equal(personLabel("  ", " "), "Unnamed");
  assert.equal(personLabel("", "", "Staff"), "Staff");
});

test("a student label always carries the admission number the school knows them by", () => {
  assert.equal(
    studentLabel({
      id: "s",
      admission_number: "ADM-001",
      first_name: "Ada",
      last_name: "Okafor",
      date_of_birth: "2016-01-01",
      status: "active",
      restriction_state: "none",
    }),
    "Ada Okafor (ADM-001)",
  );
});

test("an id index names a row and a missing id is stated, never left blank", () => {
  const index = indexByName(
    [
      { id: "a", name: "Alpha" },
      { id: "b", name: "Beta" },
    ],
    (item) => item.id,
    (item) => item.name,
  );
  assert.equal(lookupName(index, "a"), "Alpha");
  assert.equal(lookupName(index, "missing"), "Unknown");
  assert.equal(lookupName(index, null), "Unknown");
  assert.equal(lookupName(index, null, "No department"), "No department");
});

test("an offering is named from its parts and never shows a bare identifier", () => {
  const indexes = {
    subjects: { sub1: "Mathematics" },
    classes: { c1: "Class One" },
    arms: { a1: "Arm A" },
    sessions: { s1: "2026/2027" },
    terms: {},
  };
  assert.equal(
    offeringLabel(offering(), indexes),
    "Mathematics — Class One (2026/2027)",
  );
  assert.equal(
    offeringLabel(offering({ arm_id: "a1" }), indexes),
    "Mathematics — Class One — Arm A (2026/2027)",
  );
  const dangling = offeringLabel(offering({ subject_id: "gone", class_id: "gone" }), indexes);
  assert.match(dangling, /Subject/);
  assert.match(dangling, /Class/);
});

test("a teaching assignment names the staff, the offering and an optional term", () => {
  const indexes = {
    subjects: { sub1: "Mathematics" },
    classes: { c1: "Class One" },
    arms: {},
    sessions: { s1: "2026/2027" },
    terms: { t1: "Term 1" },
    offerings: { o1: offering() },
    staff: { st1: "Ada Okafor" },
  };
  assert.equal(
    teacherAssignmentLabel(
      { id: "x", staff_id: "st1", offering_id: "o1", term_id: null, revoked_at: null },
      indexes,
    ),
    "Ada Okafor — Mathematics — Class One (2026/2027)",
  );
  assert.equal(
    teacherAssignmentLabel(
      { id: "x", staff_id: "st1", offering_id: "o1", term_id: "t1", revoked_at: null },
      indexes,
    ),
    "Ada Okafor — Mathematics — Class One (2026/2027) — Term 1",
  );
  const orphan = teacherAssignmentLabel(
    { id: "x", staff_id: "gone", offering_id: "gone", term_id: null, revoked_at: null },
    indexes,
  );
  assert.match(orphan, /Staff/);
  assert.match(orphan, /Unknown offering/);
});

test("a class-teacher assignment names the class, its arm and the session", () => {
  const indexes = {
    subjects: {},
    classes: { c1: "Class One" },
    arms: { a1: "Arm A" },
    sessions: { s1: "2026/2027" },
    terms: {},
    offerings: {},
    staff: { st1: "Ada Okafor" },
  };
  assert.equal(
    classTeacherAssignmentLabel(
      { id: "x", staff_id: "st1", class_id: "c1", arm_id: null, session_id: "s1", revoked_at: null },
      indexes,
    ),
    "Ada Okafor — Class One (2026/2027)",
  );
  assert.equal(
    classTeacherAssignmentLabel(
      { id: "x", staff_id: "st1", class_id: "c1", arm_id: "a1", session_id: "s1", revoked_at: null },
      indexes,
    ),
    "Ada Okafor — Class One / Arm A (2026/2027)",
  );
});
