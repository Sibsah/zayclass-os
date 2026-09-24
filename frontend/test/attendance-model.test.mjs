import assert from "node:assert/strict";
import { test } from "node:test";

import {
  isRepeatScan,
  placementLabel,
  readCloseResult,
  readCorrection,
  readRegisterPage,
  readScanConfirmation,
  readStates,
} from "../../web/static/web/js/attendance-model.js";

test("readStates keeps only well-formed codes", () => {
  const states = readStates({
    states: [
      { code: "present", label: "Present", order_index: 0, counts_as_present: true, is_absent: false },
      { code: "", label: "Broken", order_index: 1, counts_as_present: false, is_absent: false },
      { label: "No code", order_index: 2, counts_as_present: false, is_absent: true },
      { code: "absent", order_index: 3, counts_as_present: false, is_absent: true },
    ],
  });
  assert.deepEqual(
    states.map((state) => state.code),
    ["present", "absent"],
  );
  assert.equal(readStates({}).length, 0);
  assert.equal(readStates(null).length, 0);
});

test("readScanConfirmation carries no student identifier", () => {
  const confirmation = readScanConfirmation({
    full_name: "Ada Okafor",
    class_name: "Class One",
    arm_name: "Gold",
    state_code: "present",
    state_label: "Present",
    marked_at: "2026-09-15T08:02:00+01:00",
    source: "qr",
    already_marked: false,
    message: "Attendance recorded.",
    student_id: "leaked-would-be-ignored",
  });
  assert.equal(confirmation?.full_name, "Ada Okafor");
  assert.equal(Object.hasOwn(confirmation, "student_id"), false);
  assert.equal(readScanConfirmation({ full_name: "" }), null);
  assert.equal(readScanConfirmation({}), null);
});

test("readRegisterPage bounds and describes the page it was given", () => {
  const page = readRegisterPage({
    academic_date: "2026-09-15",
    status: "open",
    total: 3,
    offset: 0,
    limit: 2,
    rows: [
      {
        record_id: "r1",
        student_id: "s1",
        full_name: "Ada",
        admission_number: "ADM-1",
        class_name: "Class One",
        arm_name: "",
        state_code: "present",
        state_label: "Present",
        marked_at: "2026-09-15T08:00:00+01:00",
        source: "qr",
      },
      { student_id: "", full_name: "Broken" },
      { record_id: null, student_id: "s2", full_name: "Bola", state_code: "", restricted: true },
    ],
    summary: {
      expected: 3,
      marked: 1,
      present: 1,
      absent: 0,
      unmarked: 2,
      counts: [{ code: "present", label: "Present", value: 1 }, { code: "bad" }],
    },
  });
  assert.equal(page?.total, 3);
  assert.deepEqual(
    page?.rows.map((row) => row.student_id),
    ["s1", "s2"],
  );
  assert.equal(page?.rows[1]?.record_id, null);
  assert.equal(page?.rows[1]?.restricted, true);
  assert.equal(page?.rows[0]?.restricted, false);
  assert.equal(page?.summary?.unmarked, 2);
  assert.equal(readRegisterPage({}), null);
  // A day with no register row is reported honestly, not as "open".
  assert.equal(readRegisterPage({ academic_date: "2026-09-15" })?.status, "not_started");
});

test("isRepeatScan ignores a card the camera just read and nothing else", () => {
  assert.equal(isRepeatScan("code-a", 1000, "code-a", 1500), true);
  assert.equal(isRepeatScan("code-a", 1000, "code-a", 5000), false);
  assert.equal(isRepeatScan("code-a", 1000, "code-b", 1500), false);
  assert.equal(isRepeatScan(null, 0, "code-a", 1500), false);
  assert.equal(isRepeatScan("code-a", 1000, "", 1500), false);
});

test("placementLabel omits empty parts rather than leaving a separator", () => {
  assert.equal(placementLabel("Class One", "Gold"), "Class One · Gold");
  assert.equal(placementLabel("Class One", ""), "Class One");
  assert.equal(placementLabel("", ""), "");
});

test("readCorrection and readCloseResult require their identifying field", () => {
  assert.equal(readCorrection({ record_id: "r1", state_code: "absent" })?.state_code, "absent");
  assert.equal(readCorrection({}), null);
  const closed = readCloseResult({
    register_id: "reg-1",
    academic_date: "2026-09-15",
    status: "closed",
    absent_recorded: 4,
  });
  assert.equal(closed?.absent_recorded, 4);
  assert.equal(readCloseResult({ status: "closed" }), null);
});
