// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
export function emptyProgress() {
    return { branch: "unknown", justEnrolled: false, accepted: false };
}
/**
 * Read the status payload defensively. Only booleans and a display name are read, and a missing or
 * non-boolean field is treated as "not yet", so a malformed payload can only hold the journey back,
 * never advance it.
 */
export function claimStatusFromApi(data) {
    if (data === null || typeof data !== "object") {
        return null;
    }
    const record = data;
    return {
        schoolName: typeof record.school_name === "string" ? record.school_name : "",
        recipientName: typeof record.recipient_name === "string" ? record.recipient_name : "",
        jobTitle: typeof record.job_title === "string" ? record.job_title : "",
        responsibilities: Array.isArray(record.responsibilities)
            ? record.responsibilities.filter((value) => typeof value === "string")
            : [],
        emailVerified: record.email_verified === true,
        authenticated: record.authenticated === true,
        mfaSatisfied: record.mfa_satisfied === true,
    };
}
/**
 * The panel for the current status and progress.
 *
 * Email control comes before account work (ADR-0025 section 4): the invitation secret never stands in
 * for it. Acceptance is terminal, and the second factor is satisfied before acceptance is offered.
 */
export function claimPanel(status, progress) {
    if (progress.accepted) {
        return "done";
    }
    if (!status.emailVerified) {
        return "verify";
    }
    if (status.mfaSatisfied) {
        return "accept";
    }
    if (progress.justEnrolled) {
        return "enroll";
    }
    if (status.authenticated) {
        return "mfa";
    }
    if (progress.branch === "existing") {
        return "existing";
    }
    if (progress.branch === "new") {
        return "new";
    }
    return "choose";
}
