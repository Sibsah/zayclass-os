// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
const BOOTSTRAP_ID = "zc-bootstrap";
/** Read the JSON the server embedded. Never throws into the page. */
export function readBootstrap() {
    const element = document.getElementById(BOOTSTRAP_ID);
    if (element === null) {
        return {};
    }
    try {
        const parsed = JSON.parse(element.textContent || "{}");
        if (parsed !== null && typeof parsed === "object") {
            return parsed;
        }
        return {};
    }
    catch {
        return {};
    }
}
