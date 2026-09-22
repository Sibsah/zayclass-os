// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The pure state model for the owner-invitation claim journey (ADR-0025).
 *
 * It decides which panel is shown from the bootstrap's own status and the choices the person has made.
 * It holds no credential, reaches no network and never decides authority: the API owns every rule and
 * the bootstrap this drives is not a principal. Keeping the transition pure is what lets the state
 * machine be unit tested without a browser.
 */

export interface ClaimStatus {
  schoolName: string;
  recipientName: string;
  jobTitle: string;
  responsibilities: string[];
  emailVerified: boolean;
  authenticated: boolean;
  mfaSatisfied: boolean;
}

export type ClaimPanel =
  | "verify"
  | "choose"
  | "new"
  | "existing"
  | "enroll"
  | "mfa"
  | "accept"
  | "done";

export type ClaimBranch = "unknown" | "new" | "existing";

export interface ClaimProgress {
  branch: ClaimBranch;
  justEnrolled: boolean;
  accepted: boolean;
}

export function emptyProgress(): ClaimProgress {
  return { branch: "unknown", justEnrolled: false, accepted: false };
}

/**
 * Read the status payload defensively. Only booleans and a display name are read, and a missing or
 * non-boolean field is treated as "not yet", so a malformed payload can only hold the journey back,
 * never advance it.
 */
export function claimStatusFromApi(data: unknown): ClaimStatus | null {
  if (data === null || typeof data !== "object") {
    return null;
  }
  const record = data as Record<string, unknown>;
  return {
    schoolName: typeof record.school_name === "string" ? record.school_name : "",
    recipientName: typeof record.recipient_name === "string" ? record.recipient_name : "",
    jobTitle: typeof record.job_title === "string" ? record.job_title : "",
    responsibilities: Array.isArray(record.responsibilities)
      ? record.responsibilities.filter((value): value is string => typeof value === "string")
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
export function claimPanel(status: ClaimStatus, progress: ClaimProgress): ClaimPanel {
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
