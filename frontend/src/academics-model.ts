// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The academics configuration model: the frozen API shapes the screen reads, and the pure helpers the
 * screen uses to turn them into a readable structure.
 *
 * It is deliberately DOM-free and total. Nothing here decides authorization: ``can`` is a convenience
 * used to hide a control, and the API enforces every permission independently. Nothing here names a
 * class, a phase, a subject, a department or a grade boundary - those are tenant data the school
 * defines, and the model only moves them around. Every function is a pure transformation of its
 * arguments, so it can be unit tested without a browser and reused by any shell module.
 */

/** A department as ``GET /api/v1/academics/overview`` returns it. */
export interface Department {
  id: string;
  name: string;
  is_archived: boolean;
}

export interface AcademicSession {
  id: string;
  name: string;
  starts_on: string;
  ends_on: string;
  is_current: boolean;
  is_archived: boolean;
}

export interface Term {
  id: string;
  session_id: string;
  name: string;
  order_index: number;
  starts_on: string;
  ends_on: string;
  is_archived: boolean;
}

export interface SchoolClass {
  id: string;
  name: string;
  order_index: number;
  department_id: string | null;
  is_archived: boolean;
}

export interface ClassArm {
  id: string;
  class_id: string;
  name: string;
  is_archived: boolean;
}

export interface ClassProgression {
  id: string;
  from_class_id: string;
  to_class_id: string | null;
  is_archived: boolean;
}

export interface Subject {
  id: string;
  name: string;
  code: string;
  is_archived: boolean;
}

/** An offering: a subject offered to a class (optionally one arm) in a session. */
export interface Offering {
  id: string;
  subject_id: string;
  class_id: string;
  arm_id: string | null;
  session_id: string;
  is_archived: boolean;
}

export interface TeacherAssignment {
  id: string;
  staff_id: string;
  offering_id: string;
  term_id: string | null;
  revoked_at: string | null;
}

export interface ClassTeacherAssignment {
  id: string;
  staff_id: string;
  class_id: string;
  arm_id: string | null;
  session_id: string;
  revoked_at: string | null;
}

export interface Student {
  id: string;
  admission_number: string;
  first_name: string;
  middle_name: string;
  last_name: string;
  date_of_birth: string;
  gender: string;
  admission_date: string | null;
  status: string;
  restriction_state: string;
}

export interface StaffProfile {
  id: string;
  user_id: string;
  first_name: string;
  last_name: string;
  job_title: string;
  category: string;
  employee_number: string;
  department_id: string | null;
  employment_status: string;
  restriction_state: string;
}

export interface Enrollment {
  id: string;
  student_id: string;
  session_id: string;
  class_id: string;
  arm_id: string | null;
  campus_id: string | null;
  status: string;
  enrolled_on: string;
}

export interface PromotionRecord {
  id: string;
  student_id: string;
  from_enrollment_id: string;
  to_enrollment_id: string | null;
  outcome: string;
  decided_by: string | null;
  decided_at: string;
  note: string;
}

/** Drop archived (retired) rows. Configuration is never deleted, so retired rows must be filtered. */
export function liveOnly<T extends { is_archived?: boolean }>(items: readonly T[]): T[] {
  return items.filter((item) => item.is_archived !== true);
}

/** Group arms by the class they belong to. A class with no live arms is simply absent. */
export function armsByClass(arms: readonly ClassArm[]): Record<string, ClassArm[]> {
  const grouped: Record<string, ClassArm[]> = {};
  for (const arm of arms) {
    const bucket = grouped[arm.class_id];
    if (bucket === undefined) {
      grouped[arm.class_id] = [arm];
    } else {
      bucket.push(arm);
    }
  }
  return grouped;
}

/** The live terms of one session, ordered by the school's own index. */
export function termsForSession(
  terms: readonly Term[],
  sessionId: string | null | undefined,
): Term[] {
  if (sessionId === null || sessionId === undefined) {
    return [];
  }
  return terms
    .filter((term) => term.session_id === sessionId)
    .sort((left, right) => left.order_index - right.order_index);
}

/** Whether the reported permissions include a codename. Convenience only; the server decides. */
export function can(permissions: unknown, codename: string): boolean {
  return Array.isArray(permissions) && permissions.some((value) => value === codename);
}

const MONTH_NAMES: readonly string[] = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

function formatIsoDate(value: string | null | undefined): string | null {
  if (value === null || value === undefined || value === "") {
    return null;
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (match === null) {
    return null;
  }
  const year = match[1];
  const month = match[2];
  const day = match[3];
  if (year === undefined || month === undefined || day === undefined) {
    return null;
  }
  const name = MONTH_NAMES[Number(month) - 1];
  const dayNumber = Number(day);
  if (name === undefined || !Number.isFinite(dayNumber)) {
    return null;
  }
  return String(dayNumber) + " " + name + " " + year;
}

/** A readable date range. Missing or malformed ends are stated rather than shown as a raw string. */
export function formatDateRange(
  startsOn: string | null | undefined,
  endsOn: string | null | undefined,
): string {
  const start = formatIsoDate(startsOn);
  const end = formatIsoDate(endsOn);
  if (start === null && end === null) {
    return "Dates not set";
  }
  if (start === null) {
    return "Until " + String(end);
  }
  if (end === null) {
    return "From " + start;
  }
  if (start === end) {
    return start;
  }
  return start + " to " + end;
}

/** A first and last name, or a neutral fallback when both are blank. */
export function personLabel(firstName: string, lastName: string, fallback = "Unnamed"): string {
  const name = (firstName.trim() + " " + lastName.trim()).trim();
  return name === "" ? fallback : name;
}

/** A student's display label, always carrying the admission number the school knows them by. */
export function studentLabel(student: Student): string {
  return personLabel(student.first_name, student.last_name, "Student") + " (" + student.admission_number + ")";
}

/** An id-to-name lookup built from a list, so a table can show names instead of raw identifiers. */
export type IdIndex = Readonly<Record<string, string>>;

export function indexByName<T>(
  items: readonly T[],
  idOf: (item: T) => string,
  labelOf: (item: T) => string,
): Record<string, string> {
  const index: Record<string, string> = {};
  for (const item of items) {
    index[idOf(item)] = labelOf(item);
  }
  return index;
}

export function lookupName(index: IdIndex, id: string | null | undefined, fallback = "Unknown"): string {
  if (id === null || id === undefined) {
    return fallback;
  }
  return index[id] ?? fallback;
}

export interface OfferingNameIndexes {
  subjects: IdIndex;
  classes: IdIndex;
  arms: IdIndex;
  sessions: IdIndex;
  terms: IdIndex;
}

export interface AssignmentNameIndexes extends OfferingNameIndexes {
  offerings: Readonly<Record<string, Offering>>;
  staff: IdIndex;
}

/** Name an offering from id-to-name indexes, so no row ever shows a bare identifier. */
export function offeringLabel(offering: Offering, indexes: OfferingNameIndexes): string {
  const subject = lookupName(indexes.subjects, offering.subject_id, "Subject");
  const className = lookupName(indexes.classes, offering.class_id, "Class");
  const arm = offering.arm_id === null ? "" : " — " + lookupName(indexes.arms, offering.arm_id, "Arm");
  const session = lookupName(indexes.sessions, offering.session_id, "Session");
  return subject + " — " + className + arm + " (" + session + ")";
}

/** Name a teacher assignment from the offering it points at and optionally the term. */
export function teacherAssignmentLabel(
  assignment: TeacherAssignment,
  indexes: AssignmentNameIndexes,
): string {
  const offering = indexes.offerings[assignment.offering_id];
  const offeringText = offering === undefined ? "Unknown offering" : offeringLabel(offering, indexes);
  const term = assignment.term_id === null ? "" : " — " + lookupName(indexes.terms, assignment.term_id, "Term");
  return lookupName(indexes.staff, assignment.staff_id, "Staff") + " — " + offeringText + term;
}

/** Name a class-teacher assignment from the class, arm and session it names. */
export function classTeacherAssignmentLabel(
  assignment: ClassTeacherAssignment,
  indexes: AssignmentNameIndexes,
): string {
  const arm = assignment.arm_id === null ? "" : " / " + lookupName(indexes.arms, assignment.arm_id, "Arm");
  return (
    lookupName(indexes.staff, assignment.staff_id, "Staff") +
    " — " +
    lookupName(indexes.classes, assignment.class_id, "Class") +
    arm +
    " (" +
    lookupName(indexes.sessions, assignment.session_id, "Session") +
    ")"
  );
}
