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

export function securityFailureMessage(status: number, code: string, fallback: string): string {
  if (status === 429) {
    return "Too many attempts. Please wait and try again.";
  }
  if (code === "step_up_required" || status === 403) {
    return "Confirm a current authentication code first, then try again.";
  }
  if (code === "reauth_required") {
    return "That password was not accepted.";
  }
  if (code === "mfa_not_enrolled" || status === 409) {
    return "No two-factor factor is enrolled for this account.";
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
