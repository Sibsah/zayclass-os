// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The People screen model: the API shapes the screen reads and the pure helpers it uses.
 *
 * Deliberately DOM-free and total, so it is unit tested without a browser. Nothing here decides
 * authorization: the gates below only hide a control, and the API enforces every permission
 * independently. No class name, phase name, subject or role name is hard-coded - those are tenant data.
 */
import { can } from "./academics-model.js";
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
};
/** The controls the acting principal may be shown. Convenience only; the API is authoritative. */
export function peopleGates(permissions) {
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
export const PERSON_KINDS = ["student", "guardian", "staff"];
export function personKindLabel(kind) {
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
export function guardianLabel(guardian) {
    const name = guardian.full_name.trim();
    return name === "" ? "Unnamed guardian" : name;
}
/** A one-line summary of a preview, used in the import panel before anything is written. */
export function importSummary(preview) {
    const noun = preview.total === 1 ? "row" : "rows";
    if (preview.errors.length === 0) {
        return preview.total + " " + noun + ", " + preview.valid + " valid. Nothing imported yet.";
    }
    return (preview.total +
        " " +
        noun +
        ", " +
        preview.valid +
        " valid, " +
        preview.errors.length +
        " with problems. Fix them and validate again.");
}
export function documentSizeLabel(bytes) {
    if (bytes < 1024) {
        return bytes + " B";
    }
    if (bytes < 1024 * 1024) {
        return (bytes / 1024).toFixed(1) + " KB";
    }
    return (bytes / (1024 * 1024)).toFixed(1) + " MB";
}
export function documentSubjectLabel(document) {
    return personKindLabel(document.subject_kind) + " document";
}
/** The name a Student row is shown under, without exposing anything the API withheld. */
export function studentLabel(student) {
    const parts = [student.first_name, student.middle_name, student.last_name].filter((part) => part.trim() !== "");
    return parts.length === 0 ? "Unnamed student" : parts.join(" ");
}
export function staffLabel(profile) {
    const parts = [profile.first_name, profile.last_name].filter((part) => part.trim() !== "");
    return parts.length === 0 ? "Unnamed staff member" : parts.join(" ");
}
/** A read-only line for one teaching assignment, e.g. "Mathematics - JSS1 A (2026/2027)". */
export function teachingAssignmentLabel(assignment) {
    const target = assignment.arm === null
        ? assignment.class
        : assignment.class + " " + assignment.arm;
    const when = assignment.term === null
        ? assignment.session
        : assignment.session + " " + assignment.term;
    return assignment.subject + " - " + target + " (" + when + ")";
}
/** A read-only line for one class-supervision assignment. */
export function supervisionAssignmentLabel(assignment) {
    const target = assignment.arm === null
        ? assignment.class
        : assignment.class + " " + assignment.arm;
    return target + " (" + assignment.session + ")";
}
