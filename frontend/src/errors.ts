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

/** The error code the API returned, when the body is an object carrying one. */
export function errorCode(data: unknown): string {
  if (data !== null && typeof data === "object" && "code" in data) {
    const { code } = data as { code?: unknown };
    return typeof code === "string" ? code : "";
  }
  return "";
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
