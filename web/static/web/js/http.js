// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
let csrfToken = "";
/** Set the per-session double-submit value the server embedded. Not a credential, never persisted. */
export function setCsrfToken(value) {
    csrfToken = value;
}
export async function apiFetch(url, options = {}) {
    const method = options.method ?? "GET";
    const headers = { Accept: "application/json" };
    const init = {
        method,
        credentials: "same-origin",
        headers,
    };
    if (method !== "GET" && method !== "HEAD" && csrfToken !== "") {
        headers["X-CSRFToken"] = csrfToken;
    }
    if (options.formData !== undefined) {
        init.body = options.formData;
    }
    else if (options.body !== undefined) {
        headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(options.body);
    }
    const response = await fetch(url, init);
    let data = null;
    try {
        data = await response.json();
    }
    catch {
        data = null;
    }
    return {
        ok: response.ok,
        status: response.status,
        retryAfter: response.headers.get("Retry-After"),
        data,
    };
}
