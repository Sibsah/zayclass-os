// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/** A repeated scan of the same code inside this window is the camera seeing one card twice. */
export const SCAN_COOLDOWN_MS = 3000;
function asRecord(value) {
    return value !== null && typeof value === "object" ? value : null;
}
function readString(record, key) {
    const value = record[key];
    return typeof value === "string" ? value : "";
}
function readNumber(record, key) {
    const value = record[key];
    return typeof value === "number" && Number.isFinite(value) ? value : 0;
}
function readBoolean(record, key) {
    return record[key] === true;
}
export function readStates(data) {
    const record = asRecord(data);
    if (record === null || !Array.isArray(record.states)) {
        return [];
    }
    const states = [];
    for (const entry of record.states) {
        const item = asRecord(entry);
        if (item === null || typeof item.code !== "string" || item.code === "") {
            continue;
        }
        states.push({
            code: item.code,
            label: readString(item, "label") || item.code,
            order_index: readNumber(item, "order_index"),
            counts_as_present: readBoolean(item, "counts_as_present"),
            is_absent: readBoolean(item, "is_absent"),
        });
    }
    return states;
}
export function readScanConfirmation(data) {
    const record = asRecord(data);
    if (record === null || typeof record.full_name !== "string" || record.full_name === "") {
        return null;
    }
    return {
        full_name: record.full_name,
        class_name: readString(record, "class_name"),
        arm_name: readString(record, "arm_name"),
        state_code: readString(record, "state_code"),
        state_label: readString(record, "state_label"),
        marked_at: readString(record, "marked_at"),
        source: readString(record, "source"),
        already_marked: readBoolean(record, "already_marked"),
        message: readString(record, "message"),
    };
}
function readSummary(value) {
    const record = asRecord(value);
    if (record === null) {
        return null;
    }
    const counts = [];
    if (Array.isArray(record.counts)) {
        for (const entry of record.counts) {
            const item = asRecord(entry);
            if (item === null || typeof item.code !== "string") {
                continue;
            }
            counts.push({
                code: item.code,
                label: readString(item, "label") || item.code,
                value: readNumber(item, "value"),
            });
        }
    }
    return {
        expected: readNumber(record, "expected"),
        marked: readNumber(record, "marked"),
        present: readNumber(record, "present"),
        absent: readNumber(record, "absent"),
        unmarked: readNumber(record, "unmarked"),
        counts,
    };
}
function readRow(value) {
    const record = asRecord(value);
    if (record === null || typeof record.student_id !== "string" || record.student_id === "") {
        return null;
    }
    const recordId = record.record_id;
    return {
        record_id: typeof recordId === "string" && recordId !== "" ? recordId : null,
        student_id: record.student_id,
        full_name: readString(record, "full_name"),
        admission_number: readString(record, "admission_number"),
        class_name: readString(record, "class_name"),
        arm_name: readString(record, "arm_name"),
        state_code: readString(record, "state_code"),
        state_label: readString(record, "state_label"),
        marked_at: typeof record.marked_at === "string" ? record.marked_at : null,
        source: readString(record, "source"),
        restricted: readBoolean(record, "restricted"),
    };
}
export function readRegisterPage(data) {
    const record = asRecord(data);
    if (record === null || typeof record.academic_date !== "string") {
        return null;
    }
    const rows = [];
    if (Array.isArray(record.rows)) {
        for (const entry of record.rows) {
            const row = readRow(entry);
            if (row !== null) {
                rows.push(row);
            }
        }
    }
    return {
        academic_date: record.academic_date,
        status: readString(record, "status") || "not_started",
        total: readNumber(record, "total"),
        offset: readNumber(record, "offset"),
        limit: readNumber(record, "limit"),
        rows,
        summary: readSummary(record.summary),
    };
}
export function readCorrection(data) {
    const record = asRecord(data);
    if (record === null || typeof record.record_id !== "string" || record.record_id === "") {
        return null;
    }
    return {
        record_id: record.record_id,
        state_code: readString(record, "state_code"),
        state_label: readString(record, "state_label"),
    };
}
export function readCloseResult(data) {
    const record = asRecord(data);
    if (record === null || typeof record.register_id !== "string" || record.register_id === "") {
        return null;
    }
    return {
        register_id: record.register_id,
        academic_date: readString(record, "academic_date"),
        status: readString(record, "status") || "closed",
        absent_recorded: readNumber(record, "absent_recorded"),
    };
}
/**
 * Whether a freshly detected code is the same card the camera just read.
 *
 * A camera reports the same QR frame many times a second. Submitting each one would multiply the
 * request; the server is idempotent, but hammering it is still wrong. The decision is pure so it can
 * be tested without a camera, and the clock is supplied rather than read so a test can pin it.
 */
export function isRepeatScan(lastCode, lastAt, code, now) {
    return code !== "" && code === lastCode && now - lastAt < SCAN_COOLDOWN_MS;
}
/** The placement line for a register row or scan confirmation, without leading or trailing separators. */
export function placementLabel(class_name, arm_name) {
    return [class_name, arm_name].filter((part) => part !== "").join(" · ");
}
