// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The People screen model: the API shapes the screen reads and the pure helpers it uses.
 *
 * Deliberately DOM-free and total, so it is unit tested without a browser. Nothing here decides
 * authorization: the gates below only hide a control, and the API enforces every permission
 * independently. No class name, phase name, subject or role name is hard-coded - those are tenant data.
 */

import { can, type StaffProfile, type Student } from "./academics-model.js";

export const PEOPLE_PERMISSIONS = {
  viewStudentList: "enrollment.view_student_list",
  createStudent: "enrollment.create_student",
  editStudent: "enrollment.edit_student",
  viewGuardianProfile: "enrollment.view_guardian_profile",
  manageGuardianProfile: "enrollment.manage_guardian_profile",
  manageRelationship: "enrollment.manage_guardian_relationship",
  importStudents: "enrollment.import_students",
  exportStudents: "enrollment.export_students",
  staffViewDirectory: "staff.view_directory",
  staffManageProfile: "staff.manage_profile",
  staffViewSensitive: "staff.view_sensitive_profile",
  authorizationAssignRole: "authorization.assign_role",
  authorizationViewRoles: "authorization.view_roles",
  viewPersonDocument: "documents.view_person_document",
  managePersonDocument: "documents.manage_person_document",
} as const;

export interface PeopleGates {
  viewStudents: boolean;
  createStudent: boolean;
  editStudent: boolean;
  viewGuardians: boolean;
  manageGuardianProfile: boolean;
  manageRelationship: boolean;
  importStudents: boolean;
  exportStudents: boolean;
  viewStaff: boolean;
  manageStaff: boolean;
  viewSensitiveStaff: boolean;
  assignRoles: boolean;
  viewRoles: boolean;
  viewDocuments: boolean;
  manageDocuments: boolean;
}

/** The controls the acting principal may be shown. Convenience only; the API is authoritative. */
export function peopleGates(permissions: unknown): PeopleGates {
  const p = PEOPLE_PERMISSIONS;
  return {
    viewStudents: can(permissions, p.viewStudentList),
    createStudent: can(permissions, p.createStudent),
    editStudent: can(permissions, p.editStudent),
    viewGuardians: can(permissions, p.viewGuardianProfile),
    manageGuardianProfile: can(permissions, p.manageGuardianProfile),
    manageRelationship: can(permissions, p.manageRelationship),
    importStudents: can(permissions, p.importStudents),
    exportStudents: can(permissions, p.exportStudents),
    viewStaff: can(permissions, p.staffViewDirectory),
    manageStaff: can(permissions, p.staffManageProfile),
    viewSensitiveStaff: can(permissions, p.staffViewSensitive),
    assignRoles: can(permissions, p.authorizationAssignRole),
    viewRoles: can(permissions, p.authorizationViewRoles),
    viewDocuments: can(permissions, p.viewPersonDocument),
    manageDocuments: can(permissions, p.managePersonDocument),
  };
}

/** A guardian profile as ``GET /api/v1/enrollment/guardians`` returns it. */
export interface GuardianRecord {
  id: string;
  full_name: string;
  phone: string;
  email: string;
  address: string;
  restriction_state: string;
}

/** A person document as ``GET /api/v1/documents/person`` returns it. The bytes are never included. */
export interface PersonDocumentView {
  id: string;
  subject_kind: string;
  subject_id: string;
  title: string;
  category: string;
  content_type: string;
  size_bytes: number;
  classification: string;
  uploaded_at: string;
}

export interface ImportRowError {
  line: number;
  message: string;
}

export interface ImportPreview {
  total: number;
  valid: number;
  errors: ImportRowError[];
  rows: Record<string, string>[];
}

export type PersonKind = "student" | "guardian" | "staff";

export const PERSON_KINDS: readonly PersonKind[] = ["student", "guardian", "staff"];

export function personKindLabel(kind: string): string {
  if (kind === "student") {
    return "Student";
  }
  if (kind === "guardian") {
    return "Guardian";
  }
  if (kind === "staff") {
    return "Staff";
  }
  return "Person";
}

export function guardianLabel(guardian: GuardianRecord): string {
  const name = guardian.full_name.trim();
  return name === "" ? "Unnamed guardian" : name;
}

/** A one-line summary of a preview, used in the import panel before anything is written. */
export function importSummary(preview: ImportPreview): string {
  const noun = preview.total === 1 ? "row" : "rows";
  if (preview.errors.length === 0) {
    return preview.total + " " + noun + ", " + preview.valid + " valid. Nothing imported yet.";
  }
  return (
    preview.total +
    " " +
    noun +
    ", " +
    preview.valid +
    " valid, " +
    preview.errors.length +
    " with problems. Fix them and validate again."
  );
}

export function documentSizeLabel(bytes: number): string {
  if (bytes < 1024) {
    return bytes + " B";
  }
  if (bytes < 1024 * 1024) {
    return (bytes / 1024).toFixed(1) + " KB";
  }
  return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}

export function documentSubjectLabel(document: PersonDocumentView): string {
  return personKindLabel(document.subject_kind) + " document";
}

/** The name a Student row is shown under, without exposing anything the API withheld. */
export function studentLabel(student: Student): string {
  const parts = [student.first_name, student.middle_name, student.last_name].filter(
    (part) => part.trim() !== "",
  );
  return parts.length === 0 ? "Unnamed student" : parts.join(" ");
}

export function staffLabel(profile: StaffProfile): string {
  const parts = [profile.first_name, profile.last_name].filter((part) => part.trim() !== "");
  return parts.length === 0 ? "Unnamed staff member" : parts.join(" ");
}

/**
 * A role the acting principal may actually delegate, as ``GET /staff/responsibilities/roles`` returns
 * it. The server has already removed the Owner template and anything outside the caller's ceiling, so
 * the list is a convenience: the assignment write re-evaluates the delegation ceiling independently.
 */
export interface DelegableRole {
  id: string;
  name: string;
}

/** One subject/class teaching assignment, as ``GET /staff/{id}/assignments`` returns it. */
export interface StaffTeachingAssignment {
  id: string;
  subject: string;
  class: string;
  arm: string | null;
  session: string;
  term: string | null;
}

/** One class-supervision (form-teacher) assignment. */
export interface StaffSupervisionAssignment {
  id: string;
  class: string;
  arm: string | null;
  session: string;
}

/** A read-only line for one teaching assignment, e.g. "Mathematics - JSS1 A (2026/2027)". */
export function teachingAssignmentLabel(assignment: StaffTeachingAssignment): string {
  const target = assignment.arm === null
    ? assignment.class
    : assignment.class + " " + assignment.arm;
  const when = assignment.term === null
    ? assignment.session
    : assignment.session + " " + assignment.term;
  return assignment.subject + " - " + target + " (" + when + ")";
}

/** A read-only line for one class-supervision assignment. */
export function supervisionAssignmentLabel(assignment: StaffSupervisionAssignment): string {
  const target = assignment.arm === null
    ? assignment.class
    : assignment.class + " " + assignment.arm;
  return target + " (" + assignment.session + ")";
}
