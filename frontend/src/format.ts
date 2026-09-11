// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * Formatting helpers. They are pure and hold no DOM reference, so they can be unit tested without a
 * browser and reused by any shell module.
 */

export const SESSION_WARNING_SECONDS = 300;

/** First letter of an email for the avatar, or "?" when absent. */
export function initialOf(email: string | undefined): string {
  const trimmed = String(email ?? "").trim();
  return trimmed === "" ? "?" : trimmed.charAt(0).toUpperCase();
}

/** A localised timestamp, or "unknown" when the value is missing or unparseable. */
export function formatWhen(value: string | undefined): string {
  if (!value) {
    return "unknown";
  }
  const moment = new Date(value);
  if (Number.isNaN(moment.getTime())) {
    return "unknown";
  }
  return moment.toLocaleString();
}

/** Seconds until an ISO instant, or null when missing or past. */
export function secondsUntil(value: string | undefined, now: number): number | null {
  if (!value) {
    return null;
  }
  const expiry = new Date(value).getTime();
  if (Number.isNaN(expiry)) {
    return null;
  }
  const secondsLeft = Math.floor((expiry - now) / 1000);
  return secondsLeft <= 0 ? null : secondsLeft;
}

/** The expiry banner copy for a session inside the warning window. */
export function sessionWarningMessage(secondsLeft: number): string {
  const minutes = Math.max(1, Math.ceil(secondsLeft / 60));
  return (
    "Your session expires in about " +
    minutes +
    " minute(s). Sign in again to continue working."
  );
}
