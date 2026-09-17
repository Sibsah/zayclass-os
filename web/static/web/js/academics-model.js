// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/** Drop archived (retired) rows. Configuration is never deleted, so retired rows must be filtered. */
export function liveOnly(items) {
    return items.filter((item) => item.is_archived !== true);
}
/** Group arms by the class they belong to. A class with no live arms is simply absent. */
export function armsByClass(arms) {
    const grouped = {};
    for (const arm of arms) {
        const bucket = grouped[arm.class_id];
        if (bucket === undefined) {
            grouped[arm.class_id] = [arm];
        }
        else {
            bucket.push(arm);
        }
    }
    return grouped;
}
/** The live terms of one session, ordered by the school's own index. */
export function termsForSession(terms, sessionId) {
    if (sessionId === null || sessionId === undefined) {
        return [];
    }
    return terms
        .filter((term) => term.session_id === sessionId)
        .sort((left, right) => left.order_index - right.order_index);
}
/** Whether the reported permissions include a codename. Convenience only; the server decides. */
export function can(permissions, codename) {
    return Array.isArray(permissions) && permissions.some((value) => value === codename);
}
const MONTH_NAMES = [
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
function formatIsoDate(value) {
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
export function formatDateRange(startsOn, endsOn) {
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
export function personLabel(firstName, lastName, fallback = "Unnamed") {
    const name = (firstName.trim() + " " + lastName.trim()).trim();
    return name === "" ? fallback : name;
}
/** A student's display label, always carrying the admission number the school knows them by. */
export function studentLabel(student) {
    return personLabel(student.first_name, student.last_name, "Student") + " (" + student.admission_number + ")";
}
export function indexByName(items, idOf, labelOf) {
    const index = {};
    for (const item of items) {
        index[idOf(item)] = labelOf(item);
    }
    return index;
}
export function lookupName(index, id, fallback = "Unknown") {
    if (id === null || id === undefined) {
        return fallback;
    }
    return index[id] ?? fallback;
}
/** Name an offering from id-to-name indexes, so no row ever shows a bare identifier. */
export function offeringLabel(offering, indexes) {
    const subject = lookupName(indexes.subjects, offering.subject_id, "Subject");
    const className = lookupName(indexes.classes, offering.class_id, "Class");
    const arm = offering.arm_id === null ? "" : " — " + lookupName(indexes.arms, offering.arm_id, "Arm");
    const session = lookupName(indexes.sessions, offering.session_id, "Session");
    return subject + " — " + className + arm + " (" + session + ")";
}
/** Name a teacher assignment from the offering it points at and optionally the term. */
export function teacherAssignmentLabel(assignment, indexes) {
    const offering = indexes.offerings[assignment.offering_id];
    const offeringText = offering === undefined ? "Unknown offering" : offeringLabel(offering, indexes);
    const term = assignment.term_id === null ? "" : " — " + lookupName(indexes.terms, assignment.term_id, "Term");
    return lookupName(indexes.staff, assignment.staff_id, "Staff") + " — " + offeringText + term;
}
/** Name a class-teacher assignment from the class, arm and session it names. */
export function classTeacherAssignmentLabel(assignment, indexes) {
    const arm = assignment.arm_id === null ? "" : " / " + lookupName(indexes.arms, assignment.arm_id, "Arm");
    return (lookupName(indexes.staff, assignment.staff_id, "Staff") +
        " — " +
        lookupName(indexes.classes, assignment.class_id, "Class") +
        arm +
        " (" +
        lookupName(indexes.sessions, assignment.session_id, "Session") +
        ")");
}
