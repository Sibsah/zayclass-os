// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Copy for the failures the API can return. The mapping is deliberately uniform: a wrong password, an
 * unknown account and a missing code are not distinguished, so the client cannot become an account
 * oracle. Pure functions, unit tested without a browser.
 */

const LOGIN_MESSAGES: Record<number, string> = {
  401: "Email or password is incorrect.",
  403: "This account cannot sign in on this address.",
  422: "Check the details you entered and try again.",
  429: "Too many attempts. Please wait a moment and try again.",
};

export function loginFailureMessage(status: number, retryAfter: string | null): string {
  if (status === 429 && retryAfter) {
    return "Too many attempts. Try again in " + retryAfter + " seconds.";
  }
  return LOGIN_MESSAGES[status] ?? "We could not sign you in. Please try again.";
}

/**
 * The error code the API returned, when the body is an object carrying one.
 *
 * The API wraps a failure as ``{"error": {"code": ...}}``; a bare ``{"code": ...}`` is also read so a
 * caller that already unwrapped the envelope still works. Neither shape is trusted for anything but
 * copy selection.
 */
export function errorCode(data: unknown): string {
  if (data === null || typeof data !== "object") {
    return "";
  }
  const record = data as Record<string, unknown>;
  if (typeof record.code === "string") {
    return record.code;
  }
  const nested = record.error;
  if (nested === null || typeof nested !== "object") {
    return "";
  }
  const nestedRecord = nested as Record<string, unknown>;
  return typeof nestedRecord.code === "string" ? nestedRecord.code : "";
}

/**
 * Copy for the step-up code entry itself, where the request under way *is* the confirmation.
 *
 * A 403 here can only mean the code was wrong, expired, already used or the session lost its factor
 * - never "you lack the capability", because the endpoint exists precisely to raise that capability's
 * freshness. Mapping it through the general taxonomy would tell the user they are "not permitted",
 * which is the defect this replaces. The 429 and 5xx branches stay distinct.
 */
export function stepUpFailureMessage(status: number): string {
  if (status === 429) {
    return "Too many attempts. Please wait a moment and try again.";
  }
  if (status === 401) {
    return "Your session has ended. Sign in again to continue.";
  }
  if (status >= 500) {
    return "Something went wrong on our side. Please try again.";
  }
  return "That code was not accepted. Check the code and try again.";
}

/**
 * The server's human explanation, when it is safe to repeat.
 *
 * The API composes its own non-disclosing ``message``; this only retrieves it, trims it, and refuses a
 * value that looks like a leaked internal (a stack frame or an unbounded blob). It is used for the
 * statuses whose message the server deliberately composed for the user - a conflict or a validation
 * complaint - never for a 403, where the copy is decided client-side so a denial cannot become a hint.
 */
export function safeServerMessage(data: unknown): string {
  const message = errorMessage(data).trim();
  if (message === "" || message.length > 300 || message.includes("\n") || message.includes("Traceback")) {
    return "";
  }
  return message;
}

export function errorMessage(data: unknown): string {
  if (data === null || typeof data !== "object") {
    return "";
  }
  const record = data as Record<string, unknown>;
  const nested = record.error;
  if (nested === null || typeof nested !== "object") {
    return "";
  }
  const value = (nested as Record<string, unknown>).message;
  return typeof value === "string" ? value : "";
}

/** The per-field problems the API attached to a 422, as short human lines. */
export function validationIssues(data: unknown): string[] {
  if (data === null || typeof data !== "object") {
    return [];
  }
  const record = data as Record<string, unknown>;
  const nested = record.error;
  if (nested === null || typeof nested !== "object") {
    return [];
  }
  const details = (nested as Record<string, unknown>).details;
  if (!Array.isArray(details)) {
    return [];
  }
  const lines: string[] = [];
  for (const issue of details.slice(0, 5)) {
    if (issue === null || typeof issue !== "object") {
      continue;
    }
    const entry = issue as Record<string, unknown>;
    const location = Array.isArray(entry.loc)
      ? entry.loc
          .filter((part) => typeof part === "string" || typeof part === "number")
          .map((part) => String(part))
          .join(".")
      : "";
    const message = typeof entry.msg === "string" ? entry.msg : "";
    const line = location === "" ? message : location + ": " + message;
    if (line !== "") {
      lines.push(line);
    }
  }
  return lines;
}

/**
 * One message for a failed write on a school-facing surface.
 *
 * The whole point is the taxonomy: a freshness demand is not a denial, a denial is not a missing
 * record, and a validation complaint is neither. Collapsing them all into "you do not have
 * capabilities" is the defect this replaces. The 403 copy is chosen here, not echoed from the server,
 * and the 422/409 copy uses the server's own non-disclosing explanation when it has one.
 */
export function mutationFailureMessage(status: number, data: unknown, fallback: string): string {
  // Some kernel refusals carry their distinguishing token as the code, others as the message (an error
  // class can share a generic ``code`` and put the reason in the message). Read either, but only to
  // choose copy; the value is never echoed back to the user.
  const code = errorCode(data);
  const message = errorMessage(data);
  const marker = (token: string): boolean => code === token || message === token;
  if (marker("step_up_required")) {
    return "For your security, confirm a current authenticator code to continue.";
  }
  if (marker("reauth_required")) {
    return "That password was not accepted. Enter your current password and try again.";
  }
  if (marker("mfa_verification_failed")) {
    return "That code was not accepted. Check the code and try again.";
  }
  if (marker("mfa_not_enrolled")) {
    return "No two-factor factor is enrolled for this account.";
  }
  if (status === 401) {
    return "Your session has ended. Sign in again to continue.";
  }
  if (status === 403) {
    return "Your account is not permitted to do that for this school.";
  }
  if (status === 404) {
    return "That record could not be found for this school.";
  }
  if (status === 409) {
    return (
      safeServerMessage(data) ||
      "That conflicts with an existing record. Check the details and try again."
    );
  }
  if (status === 422) {
    const issues = validationIssues(data);
    return issues.length > 0
      ? "Check the details you entered: " + issues.join("; ")
      : "Check the details you entered and try again.";
  }
  if (status === 429) {
    return "Too many attempts. Please wait a moment and try again.";
  }
  // A method-not-allowed is a client/server contract failure - the request reached no handler that
  // accepts it - so it is reported as our fault, never as the operation's domain failure. Collapsing
  // it into the caller's fallback is what once disguised a routing defect as "the invitation could
  // not be issued".
  if (status === 405 || marker("method_not_allowed")) {
    return "Something went wrong on our side. Please try again.";
  }
  if (status >= 500) {
    return "Something went wrong on our side. Please try again.";
  }
  return fallback;
}

/**
 * Copy for the onboarding and activation failures.
 *
 * One message covers every rejected activation code - wrong, expired, revoked, already used or issued
 * to another school - because the server refuses them all identically and the client must not turn a
 * uniform denial into a hint about which code exists. No branch echoes anything the server sent.
 */
const ONBOARDING_MESSAGES: Record<number, string> = {
  401: "Your session has ended. Sign in again to continue.",
  403: "You do not have access to change this school's setup.",
  404: "That activation code was not accepted. Check the code and try again.",
  409: "That step is not available right now. Reload the page to see the current state.",
  422: "Check the details you entered and try again.",
  429: "Too many attempts. Please wait a moment and try again.",
};

export function onboardingFailureMessage(status: number, retryAfter: string | null): string {
  if (status === 429 && retryAfter) {
    return "Too many attempts. Try again in " + retryAfter + " seconds.";
  }
  if (status >= 500) {
    return "Something went wrong on our side. Please try again.";
  }
  return ONBOARDING_MESSAGES[status] ?? "We could not complete that step. Please try again.";
}
