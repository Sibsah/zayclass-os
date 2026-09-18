import assert from "node:assert/strict";
import { test } from "node:test";

import {
  documentSizeLabel,
  documentSubjectLabel,
  guardianLabel,
  importSummary,
  peopleGates,
  personKindLabel,
  staffLabel,
  studentLabel,
} from "../../web/static/web/js/people-model.js";

test("peopleGates reads only the codenames it names", () => {
  const gates = peopleGates([
    "enrollment.view_student_list",
    "staff.view_directory",
    "documents.manage_person_document",
  ]);
  assert.equal(gates.viewStudents, true);
  assert.equal(gates.editStudent, false);
  assert.equal(gates.viewStaff, true);
  assert.equal(gates.manageDocuments, true);
  assert.equal(gates.viewDocuments, false);
  assert.equal(gates.exportStudents, false);
  assert.equal(gates.createStudent, false);
});

test("peopleGates fails closed on a non-list permission payload", () => {
  const gates = peopleGates(undefined);
  for (const value of Object.values(gates)) {
    assert.equal(value, false);
  }
});

test("studentLabel joins the parts that are present and never shows a blank", () => {
  assert.equal(
    studentLabel({ first_name: "Ada", middle_name: "Ngozi", last_name: "Okafor" }),
    "Ada Ngozi Okafor",
  );
  assert.equal(
    studentLabel({ first_name: "Ada", middle_name: "  ", last_name: "Okafor" }),
    "Ada Okafor",
  );
  assert.equal(
    studentLabel({ first_name: "", middle_name: "", last_name: "" }),
    "Unnamed student",
  );
});

test("staffLabel joins the employment record's name parts", () => {
  assert.equal(staffLabel({ first_name: "Tunde", last_name: "Obi" }), "Tunde Obi");
  assert.equal(staffLabel({ first_name: "", last_name: "" }), "Unnamed staff member");
});

test("personKindLabel names every subject kind", () => {
  assert.equal(personKindLabel("student"), "Student");
  assert.equal(personKindLabel("guardian"), "Guardian");
  assert.equal(personKindLabel("staff"), "Staff");
  assert.equal(personKindLabel("other"), "Person");
});

test("guardianLabel never returns an empty name", () => {
  assert.equal(guardianLabel({ full_name: "Parent Okafor" }), "Parent Okafor");
  assert.equal(guardianLabel({ full_name: "   " }), "Unnamed guardian");
});

test("importSummary reports valid rows, problems and that nothing is written", () => {
  const clean = importSummary({ total: 2, valid: 2, errors: [], rows: [] });
  assert.match(clean, /2 rows/);
  assert.match(clean, /Nothing imported yet/);

  const dirty = importSummary({
    total: 2,
    valid: 1,
    errors: [{ line: 2, message: "bad date" }],
    rows: [],
  });
  assert.match(dirty, /1 valid/);
  assert.match(dirty, /1 with problems/);

  const single = importSummary({ total: 1, valid: 1, errors: [], rows: [] });
  assert.match(single, /1 row,/);
});

test("documentSizeLabel scales the unit", () => {
  assert.equal(documentSizeLabel(512), "512 B");
  assert.equal(documentSizeLabel(2048), "2.0 KB");
  assert.equal(documentSizeLabel(3 * 1024 * 1024), "3.0 MB");
});

test("documentSubjectLabel names the person kind, not the classification", () => {
  assert.equal(documentSubjectLabel({ subject_kind: "guardian" }), "Guardian document");
});
