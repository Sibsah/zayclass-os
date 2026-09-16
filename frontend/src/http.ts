// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The one same-origin transport. Credentials ride on the HttpOnly cookie, so every call opts into
 * `same-origin` and nothing is added to client storage. A state-changing call carries the CSRF proof
 * the server embedded, which the API checks before it acts on the ambient cookie. The proof is held
 * in memory only.
 */

export interface ApiResult {
  ok: boolean;
  status: number;
  retryAfter: string | null;
  data: unknown;
}

export interface ApiOptions {
  method?: string;
  body?: unknown;
  /**
   * A multipart body, used for the validated binary uploads (the only one is the school logo). When
   * set, ``body`` is ignored and no ``Content-Type`` is written: the browser must choose the multipart
   * boundary itself, and a hand-set JSON content type would corrupt the request.
   */
  formData?: FormData;
}

let csrfToken = "";

/** Set the per-session double-submit value the server embedded. Not a credential, never persisted. */
export function setCsrfToken(value: string): void {
  csrfToken = value;
}

export async function apiFetch(url: string, options: ApiOptions = {}): Promise<ApiResult> {
  const method = options.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  const init: RequestInit = {
    method,
    credentials: "same-origin",
    headers,
  };
  if (method !== "GET" && method !== "HEAD" && csrfToken !== "") {
    headers["X-CSRFToken"] = csrfToken;
  }
  if (options.formData !== undefined) {
    init.body = options.formData;
  } else if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body);
  }
  const response = await fetch(url, init);
  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  return {
    ok: response.ok,
    status: response.status,
    retryAfter: response.headers.get("Retry-After"),
    data,
  };
}
