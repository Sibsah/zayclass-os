// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Pure readers and formatters for the daily-attendance workspace.
 *
 * Kept apart from the page controller so the shape of what the server returns can be unit tested
 * without a browser. Every reader treats the response as untrusted: it accepts a value only of the
 * expected primitive type and otherwise drops it, and it never invents a field the API did not send.
 * The scanner confirmation deliberately has no student-identifier field - the API does not send one,
 * and a client that has no place to put it cannot accidentally display or trust it.
 */

export interface AttendanceState {
  code: string;
  label: string;
  order_index: number;
  counts_as_present: boolean;
  is_absent: boolean;
}

export interface ScanConfirmation {
  full_name: string;
  class_name: string;
  arm_name: string;
  state_code: string;
  state_label: string;
  marked_at: string;
  source: string;
  already_marked: boolean;
  message: string;
}

export interface RegisterRow {
  record_id: string | null;
  student_id: string;
  full_name: string;
  admission_number: string;
  class_name: string;
  arm_name: string;
  state_code: string;
  state_label: string;
  marked_at: string | null;
  source: string;
  restricted: boolean;
}

export interface CountLine {
  code: string;
  label: string;
  value: number;
}

export interface AttendanceSummary {
  expected: number;
  marked: number;
  present: number;
  absent: number;
  unmarked: number;
  counts: CountLine[];
}

export interface RegisterPage {
  academic_date: string;
  status: string;
  total: number;
  offset: number;
  limit: number;
  rows: RegisterRow[];
  summary: AttendanceSummary | null;
}

export interface CorrectionResult {
  record_id: string;
  state_code: string;
  state_label: string;
}

export interface CloseResult {
  register_id: string;
  academic_date: string;
  status: string;
  absent_recorded: number;
}

/** A repeated scan of the same code inside this window is the camera seeing one card twice. */
export const SCAN_COOLDOWN_MS = 3000;

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" ? (value as Record<string, unknown>) : null;
}

function readString(record: Record<string, unknown>, key: string): string {
  const value = record[key];
  return typeof value === "string" ? value : "";
}

function readNumber(record: Record<string, unknown>, key: string): number {
  const value = record[key];
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function readBoolean(record: Record<string, unknown>, key: string): boolean {
  return record[key] === true;
}

export function readStates(data: unknown): AttendanceState[] {
  const record = asRecord(data);
  if (record === null || !Array.isArray(record.states)) {
    return [];
  }
  const states: AttendanceState[] = [];
  for (const entry of record.states) {
    const item = asRecord(entry);
    if (item === null || typeof item.code !== "string" || item.code === "") {
      continue;
    }
    states.push({
      code: item.code,
      label: readString(item, "label") || item.code,
      order_index: readNumber(item, "order_index"),
      counts_as_present: readBoolean(item, "counts_as_present"),
      is_absent: readBoolean(item, "is_absent"),
    });
  }
  return states;
}

export function readScanConfirmation(data: unknown): ScanConfirmation | null {
  const record = asRecord(data);
  if (record === null || typeof record.full_name !== "string" || record.full_name === "") {
    return null;
  }
  return {
    full_name: record.full_name,
    class_name: readString(record, "class_name"),
    arm_name: readString(record, "arm_name"),
    state_code: readString(record, "state_code"),
    state_label: readString(record, "state_label"),
    marked_at: readString(record, "marked_at"),
    source: readString(record, "source"),
    already_marked: readBoolean(record, "already_marked"),
    message: readString(record, "message"),
  };
}

function readSummary(value: unknown): AttendanceSummary | null {
  const record = asRecord(value);
  if (record === null) {
    return null;
  }
  const counts: CountLine[] = [];
  if (Array.isArray(record.counts)) {
    for (const entry of record.counts) {
      const item = asRecord(entry);
      if (item === null || typeof item.code !== "string") {
        continue;
      }
      counts.push({
        code: item.code,
        label: readString(item, "label") || item.code,
        value: readNumber(item, "value"),
      });
    }
  }
  return {
    expected: readNumber(record, "expected"),
    marked: readNumber(record, "marked"),
    present: readNumber(record, "present"),
    absent: readNumber(record, "absent"),
    unmarked: readNumber(record, "unmarked"),
    counts,
  };
}

function readRow(value: unknown): RegisterRow | null {
  const record = asRecord(value);
  if (record === null || typeof record.student_id !== "string" || record.student_id === "") {
    return null;
  }
  const recordId = record.record_id;
  return {
    record_id: typeof recordId === "string" && recordId !== "" ? recordId : null,
    student_id: record.student_id,
    full_name: readString(record, "full_name"),
    admission_number: readString(record, "admission_number"),
    class_name: readString(record, "class_name"),
    arm_name: readString(record, "arm_name"),
    state_code: readString(record, "state_code"),
    state_label: readString(record, "state_label"),
    marked_at: typeof record.marked_at === "string" ? record.marked_at : null,
    source: readString(record, "source"),
    restricted: readBoolean(record, "restricted"),
  };
}

export function readRegisterPage(data: unknown): RegisterPage | null {
  const record = asRecord(data);
  if (record === null || typeof record.academic_date !== "string") {
    return null;
  }
  const rows: RegisterRow[] = [];
  if (Array.isArray(record.rows)) {
    for (const entry of record.rows) {
      const row = readRow(entry);
      if (row !== null) {
        rows.push(row);
      }
    }
  }
  return {
    academic_date: record.academic_date,
    status: readString(record, "status") || "not_started",
    total: readNumber(record, "total"),
    offset: readNumber(record, "offset"),
    limit: readNumber(record, "limit"),
    rows,
    summary: readSummary(record.summary),
  };
}

export function readCorrection(data: unknown): CorrectionResult | null {
  const record = asRecord(data);
  if (record === null || typeof record.record_id !== "string" || record.record_id === "") {
    return null;
  }
  return {
    record_id: record.record_id,
    state_code: readString(record, "state_code"),
    state_label: readString(record, "state_label"),
  };
}

export function readCloseResult(data: unknown): CloseResult | null {
  const record = asRecord(data);
  if (record === null || typeof record.register_id !== "string" || record.register_id === "") {
    return null;
  }
  return {
    register_id: record.register_id,
    academic_date: readString(record, "academic_date"),
    status: readString(record, "status") || "closed",
    absent_recorded: readNumber(record, "absent_recorded"),
  };
}

/**
 * Whether a freshly detected code is the same card the camera just read.
 *
 * A camera reports the same QR frame many times a second. Submitting each one would multiply the
 * request; the server is idempotent, but hammering it is still wrong. The decision is pure so it can
 * be tested without a camera, and the clock is supplied rather than read so a test can pin it.
 */
export function isRepeatScan(
  lastCode: string | null,
  lastAt: number,
  code: string,
  now: number,
): boolean {
  return code !== "" && code === lastCode && now - lastAt < SCAN_COOLDOWN_MS;
}

/** The placement line for a register row or scan confirmation, without leading or trailing separators. */
export function placementLabel(class_name: string, arm_name: string): string {
  return [class_name, arm_name].filter((part) => part !== "").join(" · ");
}
