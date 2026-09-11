// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * Register the offline worker, but only when the static origin is the page origin. It is served from
 * the origin root so its scope is the whole site. Registration is best-effort: the shell is fully
 * functional without it, so a failure must not surface.
 */
export function registerServiceWorker(staticUrl) {
    if (!("serviceWorker" in navigator)) {
        return;
    }
    const staticOrigin = new URL(staticUrl, window.location.origin).origin;
    if (staticOrigin !== window.location.origin) {
        return;
    }
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("/service-worker.js").catch(() => { });
    });
}
