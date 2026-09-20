// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The People screen: student, guardian and staff management for a bound school.
 *
 * The server renders the frame; this module fills it from the enrollment and document APIs and wires
 * interactions. It holds no authorization logic: every gate below is a convenience that hides a
 * control, and the API re-checks the permission, the object and the tenant on every call. It writes
 * with ``textContent`` only, never persists a credential, and never reads client storage.
 */
import {} from "./academics-model.js";
import { clearAlert, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { documentSizeLabel, documentSubjectLabel, guardianLabel, importSummary, peopleGates, personKindLabel, staffLabel, studentLabel, } from "./people-model.js";
const ENROLLMENT = "/api/v1/enrollment";
const DOCUMENTS = "/api/v1/documents";
function emptyState() {
    return {
        students: [],
        guardians: [],
        staff: [],
        children: [],
        documents: [],
        subject: null,
        sensitive: {},
        preview: null,
        previewCsv: "",
    };
}
function readList(data, key) {
    if (data === null || typeof data !== "object") {
        return [];
    }
    const value = data[key];
    return Array.isArray(value) ? value : [];
}
function make(tag, className, text) {
    const element = document.createElement(tag);
    if (className !== undefined) {
        element.className = className;
    }
    if (text !== undefined) {
        element.textContent = text;
    }
    return element;
}
function button(label, variant, onClick) {
    const element = document.createElement("button");
    element.type = "button";
    element.className =
        variant === "primary"
            ? "zc-button zc-button--primary"
            : variant === "danger"
                ? "zc-button zc-button--danger"
                : "zc-button zc-button--quiet";
    element.textContent = label;
    element.addEventListener("click", onClick);
    return element;
}
function section(title, children, id) {
    const wrapper = make("section", "zc-section");
    if (id !== undefined) {
        wrapper.id = id;
    }
    wrapper.append(make("h2", "zc-section__title", title));
    for (const child of children) {
        wrapper.append(child);
    }
    return wrapper;
}
function tableView(headers, rows) {
    const wrapper = make("div", "zc-table-wrap");
    const table = make("table", "zc-table");
    const thead = document.createElement("thead");
    const headRow = document.createElement("tr");
    for (const header of headers) {
        const th = make("th", undefined, header);
        th.setAttribute("scope", "col");
        headRow.append(th);
    }
    thead.append(headRow);
    const tbody = document.createElement("tbody");
    for (const row of rows) {
        const tr = document.createElement("tr");
        for (const cell of row) {
            const td = document.createElement("td");
            if (Array.isArray(cell)) {
                for (const child of cell) {
                    td.append(child);
                }
            }
            else {
                td.append(cell);
            }
            tr.append(td);
        }
        tbody.append(tr);
    }
    table.append(thead, tbody);
    wrapper.append(table);
    return wrapper;
}
let fieldSequence = 0;
function buildForm(fields, submitLabel) {
    const form = document.createElement("form");
    form.className = "zc-form zc-inline-form";
    const controls = {};
    for (const field of fields) {
        const wrapper = make("div", "zc-field");
        const id = "zc-ppl-" + String(fieldSequence);
        fieldSequence += 1;
        const label = document.createElement("label");
        label.className = "zc-label";
        label.htmlFor = id;
        label.textContent = field.label;
        wrapper.append(label);
        let control;
        if (field.kind === "select") {
            const select = document.createElement("select");
            select.className = "zc-input";
            for (const option of field.options ?? []) {
                const element = document.createElement("option");
                element.value = option.value;
                element.textContent = option.label;
                select.append(element);
            }
            control = select;
        }
        else if (field.kind === "textarea") {
            const textarea = document.createElement("textarea");
            textarea.className = "zc-input";
            textarea.rows = 6;
            control = textarea;
        }
        else {
            const input = document.createElement("input");
            input.className = "zc-input";
            input.type = field.kind;
            if (field.required === true) {
                input.required = true;
            }
            control = input;
        }
        control.id = id;
        control.name = field.name;
        controls[field.name] = control;
        wrapper.append(control);
        form.append(wrapper);
    }
    const submit = document.createElement("button");
    submit.type = "submit";
    submit.className = "zc-button zc-button--primary";
    submit.textContent = submitLabel;
    form.append(submit);
    const read = () => {
        const values = {};
        for (const [name, control] of Object.entries(controls)) {
            if (control instanceof HTMLInputElement && control.type === "file") {
                values[name] = control.files !== null && control.files.length > 0 ? control.files[0] ?? null : null;
            }
            else {
                values[name] = control.value;
            }
        }
        return values;
    };
    return { form, read };
}
function stringValue(values, key) {
    const value = values[key];
    return typeof value === "string" ? value.trim() : "";
}
export function initPeople(config, permissions) {
    const found = document.querySelector("[data-people]");
    if (found === null) {
        return;
    }
    const root = found;
    // A focused workspace shows one concept only. The focus is presentation: the API still authorizes
    // every read and write, so a page that hides a section grants nothing by hiding it.
    const focus = root.dataset.peopleFocus ?? "";
    const body = root.querySelector("[data-people-body]");
    const loading = root.querySelector("[data-people-loading]");
    if (body === null) {
        return;
    }
    const bodyElement = body;
    const alertBox = document.getElementById("zc-people-alert");
    const tabs = document.querySelector("[data-people-tabs]");
    const loginPath = config.loginPath ?? "/login";
    const gates = peopleGates(permissions);
    const state = emptyState();
    function sessionExpired() {
        window.location.assign(loginPath);
    }
    function openEditor(host, fields, submitLabel, onSubmit) {
        const built = buildForm(fields, submitLabel);
        built.form.append(button("Cancel", "quiet", () => render()));
        built.form.addEventListener("submit", (event) => {
            event.preventDefault();
            void onSubmit(built.read());
        });
        host.replaceChildren(built.form);
        built.form.querySelector("input, select, textarea")?.focus();
    }
    async function reload() {
        try {
            // A focused workspace reads only what its section needs. Guardians still read the student list
            // because linking a child to a guardian is part of the guardian experience.
            const wantStudents = focus === "" || focus === "students" || focus === "guardians";
            const wantGuardians = focus === "" || focus === "guardians";
            const wantStaff = focus === "" || focus === "staff";
            const [students, guardians, staff] = await Promise.all([
                wantStudents ? apiFetch(ENROLLMENT + "/students") : Promise.resolve(null),
                gates.viewGuardians && wantGuardians
                    ? apiFetch(ENROLLMENT + "/guardians")
                    : Promise.resolve(null),
                gates.viewStaff && wantStaff
                    ? apiFetch(ENROLLMENT + "/staff-directory")
                    : Promise.resolve(null),
            ]);
            if (students !== null && students.status === 401) {
                sessionExpired();
                return false;
            }
            state.students = students !== null && students.ok ? readList(students.data, "students") : [];
            state.guardians =
                guardians !== null && guardians.ok
                    ? readList(guardians.data, "guardians")
                    : [];
            state.staff =
                staff !== null && staff.ok ? readList(staff.data, "staff") : [];
            clearAlert(alertBox);
            render();
            if (loading !== null) {
                loading.hidden = true;
            }
            bodyElement.hidden = false;
            return true;
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            if (loading !== null) {
                loading.hidden = true;
            }
            return false;
        }
    }
    async function mutate(url, options, onSuccess) {
        try {
            const result = await apiFetch(url, options);
            if (result.ok) {
                if (onSuccess !== undefined) {
                    onSuccess();
                }
                return await reload();
            }
            if (result.status === 401) {
                sessionExpired();
                return false;
            }
            setAlert(alertBox, gateMessage(result.status), "error");
            return false;
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            return false;
        }
    }
    function gateMessage(status) {
        if (status === 403) {
            return "Your account does not have that capability for this school.";
        }
        if (status === 404) {
            return "That record could not be found for this school.";
        }
        if (status === 409) {
            return "That conflicts with an existing record. Check the details and try again.";
        }
        if (status === 422) {
            return "Check the details you entered and try again.";
        }
        return "The action could not be completed. Please try again.";
    }
    async function loadDocuments(kind, id, label) {
        state.subject = { kind, id, label };
        render();
        try {
            const result = await apiFetch(DOCUMENTS + "/person?subject_kind=" + kind + "&subject_id=" + encodeURIComponent(id));
            if (result.status === 401) {
                sessionExpired();
                return;
            }
            state.documents = result.ok ? readList(result.data, "documents") : [];
        }
        catch {
            state.documents = [];
        }
        render();
    }
    function documentsPanel() {
        const subject = state.subject;
        if (subject === null) {
            return null;
        }
        const children = [
            make("p", "zc-muted", personKindLabel(subject.kind) + ": " + subject.label),
        ];
        if (state.documents.length === 0) {
            children.push(make("p", "zc-empty", "No active documents are held for this person."));
        }
        else {
            children.push(tableView(["Title", "Type", "Size", "Classification", ""], state.documents.map((document) => {
                const actions = [];
                if (gates.viewDocuments) {
                    actions.push(button("Open", "quiet", () => {
                        void (async () => {
                            const result = await apiFetch(DOCUMENTS + "/person/" + encodeURIComponent(document.id) + "/download");
                            const url = result.ok && result.data !== null && typeof result.data === "object"
                                ? result.data.url
                                : undefined;
                            if (typeof url === "string") {
                                window.open(url, "_blank", "noopener");
                            }
                            else {
                                setAlert(alertBox, "The document reference could not be created.", "error");
                            }
                        })();
                    }));
                }
                if (gates.manageDocuments) {
                    actions.push(button("Revoke", "danger", () => {
                        const reason = window.prompt("Reason for revoking access to this document:");
                        if (reason === null || reason.trim() === "") {
                            return;
                        }
                        void mutate(DOCUMENTS + "/person/" + encodeURIComponent(document.id) + "/revoke", { method: "POST", body: { reason: reason.trim() } }, () => {
                            state.documents = state.documents.filter((item) => item.id !== document.id);
                        });
                    }));
                }
                return [
                    document.title,
                    documentSubjectLabel(document),
                    documentSizeLabel(document.size_bytes),
                    document.classification,
                    actions,
                ];
            })));
        }
        if (gates.manageDocuments) {
            const host = make("div");
            children.push(host);
            openEditor(host, [
                { name: "title", label: "Document title", kind: "text", required: true },
                { name: "category", label: "Category", kind: "text" },
                { name: "reason", label: "Reason", kind: "text", required: true },
                { name: "file", label: "File (PDF, PNG or JPEG)", kind: "file", required: true },
            ], "Attach document", async (values) => {
                const file = values["file"];
                if (!(file instanceof File)) {
                    setAlert(alertBox, "Choose a PDF, PNG or JPEG file.", "error");
                    return false;
                }
                const formData = new FormData();
                formData.append("subject_kind", subject.kind);
                formData.append("subject_id", subject.id);
                formData.append("title", stringValue(values, "title"));
                formData.append("category", stringValue(values, "category"));
                formData.append("reason", stringValue(values, "reason"));
                formData.append("file", file);
                const ok = await mutate(DOCUMENTS + "/person", { method: "POST", formData });
                if (ok) {
                    await loadDocuments(subject.kind, subject.id, subject.label);
                }
                return ok;
            });
        }
        children.push(button("Close document panel", "quiet", () => {
            state.subject = null;
            state.documents = [];
            render();
        }));
        return section("Documents", children);
    }
    function studentsSection() {
        const children = [
            make("p", "zc-muted", "Students belong to the school, and their placement is recorded per session rather than on " +
                "the person."),
        ];
        if (state.students.length === 0) {
            children.push(make("p", "zc-empty", "No students are recorded yet."));
        }
        else {
            children.push(tableView(["Admission number", "Name", "Gender", "Status", ""], state.students.map((student) => {
                const actions = [];
                if (gates.editStudent) {
                    actions.push(button("Edit name", "quiet", () => {
                        const firstName = window.prompt("First name:", student.first_name);
                        if (firstName === null || firstName.trim() === "") {
                            return;
                        }
                        const lastName = window.prompt("Last name:", student.last_name);
                        if (lastName === null || lastName.trim() === "") {
                            return;
                        }
                        void mutate(ENROLLMENT + "/students/" + encodeURIComponent(student.id), {
                            method: "PATCH",
                            body: {
                                first_name: firstName.trim(),
                                last_name: lastName.trim(),
                            },
                        });
                    }));
                }
                if (gates.viewDocuments) {
                    actions.push(button("Documents", "quiet", () => {
                        void loadDocuments("student", student.id, studentLabel(student));
                    }));
                }
                actions.push(button("ID card", "quiet", () => {
                    const path = config.studentCardPath ?? "/app/students/card/";
                    window.location.assign(path + "?student=" + encodeURIComponent(student.id));
                }));
                return [
                    student.admission_number,
                    studentLabel(student),
                    student.gender === "" ? "—" : student.gender,
                    student.status,
                    actions,
                ];
            })));
        }
        if (gates.createStudent) {
            const host = make("div");
            children.push(host);
            openEditor(host, [
                { name: "admission_number", label: "Admission number", kind: "text", required: true },
                { name: "first_name", label: "First name", kind: "text", required: true },
                { name: "middle_name", label: "Middle name", kind: "text" },
                { name: "last_name", label: "Last name", kind: "text", required: true },
                { name: "gender", label: "Gender", kind: "text" },
                { name: "date_of_birth", label: "Date of birth", kind: "date", required: true },
                { name: "admission_date", label: "Admission date", kind: "date" },
            ], "Add student", (values) => {
                const body = {
                    admission_number: stringValue(values, "admission_number"),
                    first_name: stringValue(values, "first_name"),
                    middle_name: stringValue(values, "middle_name"),
                    last_name: stringValue(values, "last_name"),
                    gender: stringValue(values, "gender"),
                    date_of_birth: stringValue(values, "date_of_birth"),
                };
                const admitted = stringValue(values, "admission_date");
                if (admitted !== "") {
                    body["admission_date"] = admitted;
                }
                return mutate(ENROLLMENT + "/students", { method: "POST", body });
            });
        }
        if (gates.importStudents || gates.exportStudents) {
            children.push(importExportPanel());
        }
        return section("Students", children, "zc-people-students");
    }
    function importExportPanel() {
        const children = [];
        if (gates.importStudents) {
            const host = make("div");
            children.push(make("p", "zc-muted", "Import runs template, upload, validation, preview, explicit confirmation, then one " +
                "transaction. Nothing is written until you confirm."));
            children.push(host);
            openEditor(host, [
                { name: "csv_text", label: "CSV rows", kind: "textarea", required: true },
                { name: "reason", label: "Reason", kind: "text" },
            ], "Validate", async (values) => {
                const csvText = stringValue(values, "csv_text");
                try {
                    const result = await apiFetch(ENROLLMENT + "/students/import/preview", {
                        method: "POST",
                        body: { csv_text: csvText },
                    });
                    if (result.status === 401) {
                        sessionExpired();
                        return false;
                    }
                    if (!result.ok) {
                        setAlert(alertBox, gateMessage(result.status), "error");
                        return false;
                    }
                    const data = result.data;
                    if (data === null || typeof data !== "object") {
                        setAlert(alertBox, "The validation result could not be read.", "error");
                        return false;
                    }
                    state.preview = data;
                    state.previewCsv = csvText;
                    render();
                    return true;
                }
                catch {
                    setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                    return false;
                }
            });
            const preview = state.preview;
            if (preview !== null) {
                children.push(make("p", "zc-muted", importSummary(preview)));
                if (preview.errors.length > 0) {
                    children.push(tableView(["Line", "Problem"], preview.errors.map((error) => [String(error.line), error.message])));
                }
                else if (preview.valid > 0) {
                    children.push(button("Confirm import", "primary", () => {
                        const reason = window.prompt("Reason for importing these students:");
                        if (reason === null || reason.trim() === "") {
                            return;
                        }
                        void mutate(ENROLLMENT + "/students/import/confirm", { method: "POST", body: { csv_text: state.previewCsv, reason: reason.trim() } }, () => {
                            state.preview = null;
                        });
                    }));
                }
            }
        }
        if (gates.exportStudents) {
            children.push(button("Export students as CSV", "quiet", () => {
                const reason = window.prompt("Reason for exporting student data:");
                if (reason === null || reason.trim() === "") {
                    return;
                }
                void (async () => {
                    try {
                        const result = await apiFetch(ENROLLMENT + "/students/export", {
                            method: "POST",
                            body: { reason: reason.trim() },
                        });
                        if (result.status === 401) {
                            sessionExpired();
                            return;
                        }
                        if (!result.ok) {
                            setAlert(alertBox, gateMessage(result.status), "error");
                            return;
                        }
                        const csv = result.data !== null && typeof result.data === "object"
                            ? result.data.csv
                            : undefined;
                        if (typeof csv !== "string") {
                            setAlert(alertBox, "The export could not be produced.", "error");
                            return;
                        }
                        const blob = new Blob([csv], { type: "text/csv" });
                        const url = URL.createObjectURL(blob);
                        const anchor = document.createElement("a");
                        anchor.href = url;
                        anchor.download = "students.csv";
                        anchor.click();
                        URL.revokeObjectURL(url);
                    }
                    catch {
                        setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
                    }
                })();
            }));
        }
        return section("Import and export", children);
    }
    function guardiansSection() {
        const children = [
            make("p", "zc-muted", "A guardian reaches a child only through an explicit relationship. Contact data is shown only " +
                "to staff who hold the guardian-profile capability."),
        ];
        if (state.guardians.length === 0) {
            children.push(make("p", "zc-empty", "No guardian profiles are recorded yet."));
        }
        else {
            children.push(tableView(["Name", "Phone", "Email", ""], state.guardians.map((guardian) => {
                const actions = [];
                actions.push(button("Children", "quiet", () => {
                    void (async () => {
                        try {
                            const result = await apiFetch(ENROLLMENT + "/guardians/" + encodeURIComponent(guardian.id) + "/children");
                            state.children = result.ok ? readList(result.data, "students") : [];
                        }
                        catch {
                            state.children = [];
                        }
                        selectedGuardian = guardian;
                        render();
                    })();
                }));
                if (gates.viewDocuments) {
                    actions.push(button("Documents", "quiet", () => {
                        void loadDocuments("guardian", guardian.id, guardianLabel(guardian));
                    }));
                }
                return [guardianLabel(guardian), guardian.phone, guardian.email, actions];
            })));
        }
        if (selectedGuardian !== null) {
            children.push(childrenPanel(selectedGuardian));
        }
        if (gates.manageGuardianProfile) {
            const host = make("div");
            children.push(host);
            openEditor(host, [
                { name: "full_name", label: "Full name", kind: "text", required: true },
                { name: "phone", label: "Phone", kind: "text" },
                { name: "email", label: "Email", kind: "text" },
                { name: "address", label: "Address", kind: "text" },
            ], "Add guardian", (values) => mutate(ENROLLMENT + "/guardians/profiles", {
                method: "POST",
                body: {
                    full_name: stringValue(values, "full_name"),
                    phone: stringValue(values, "phone"),
                    email: stringValue(values, "email"),
                    address: stringValue(values, "address"),
                },
            }));
        }
        return section("Guardians", children, "zc-people-guardians");
    }
    let selectedGuardian = null;
    function childrenPanel(guardian) {
        const children = [
            make("p", "zc-muted", "Children linked to " + guardianLabel(guardian) + " by an active relationship."),
        ];
        if (state.children.length === 0) {
            children.push(make("p", "zc-empty", "No child is currently linked to this guardian."));
        }
        else {
            children.push(tableView(["Admission number", "Name"], state.children.map((student) => [student.admission_number, studentLabel(student)])));
        }
        if (gates.manageRelationship) {
            const host = make("div");
            children.push(host);
            openEditor(host, [
                {
                    name: "student_id",
                    label: "Student",
                    kind: "select",
                    required: true,
                    options: state.students.map((student) => ({
                        value: student.id,
                        label: studentLabel(student) + " (" + student.admission_number + ")",
                    })),
                },
                { name: "relationship", label: "Relationship", kind: "text", required: true },
                { name: "reason", label: "Reason", kind: "text", required: true },
            ], "Link child", (values) => mutate(ENROLLMENT + "/guardian-relationships", {
                method: "POST",
                body: {
                    student_id: stringValue(values, "student_id"),
                    guardian_id: guardian.id,
                    relationship: stringValue(values, "relationship"),
                    reason: stringValue(values, "reason"),
                },
            }));
        }
        children.push(button("Close", "quiet", () => {
            selectedGuardian = null;
            state.children = [];
            render();
        }));
        return section("Guardian children", children);
    }
    function staffSection() {
        const children = [
            make("p", "zc-muted", "A staff member's job title and category describe their work. Neither is an authorization " +
                "control; capabilities come from the permissions assigned to the account."),
        ];
        if (state.staff.length === 0) {
            children.push(make("p", "zc-empty", "No staff employment records are recorded yet."));
        }
        else {
            children.push(tableView(["Name", "Job title", "Category", "Status", ""], state.staff.map((profile) => {
                const actions = [];
                if (gates.viewSensitiveStaff) {
                    actions.push(button("Sensitive details", "quiet", () => {
                        void (async () => {
                            try {
                                const result = await apiFetch(ENROLLMENT + "/staff-directory/" + encodeURIComponent(profile.id) + "/sensitive");
                                const data = result.ok ? result.data : null;
                                if (data !== null && typeof data === "object") {
                                    const record = data;
                                    state.sensitive[profile.id] = {
                                        date_of_birth: typeof record.date_of_birth === "string" ? record.date_of_birth : null,
                                        personal_phone: typeof record.personal_phone === "string" ? record.personal_phone : "",
                                    };
                                }
                                else {
                                    setAlert(alertBox, gateMessage(result.status), "error");
                                }
                            }
                            catch {
                                setAlert(alertBox, "The server could not be reached.", "error");
                            }
                            render();
                        })();
                    }));
                }
                if (gates.viewDocuments) {
                    actions.push(button("Documents", "quiet", () => {
                        void loadDocuments("staff", profile.id, staffLabel(profile));
                    }));
                }
                const sensitive = state.sensitive[profile.id];
                return [
                    staffLabel(profile),
                    profile.job_title === "" ? "—" : profile.job_title,
                    profile.category,
                    profile.employment_status,
                    actions,
                ].map((cell, index) => {
                    if (index !== 0 || sensitive === undefined) {
                        return cell;
                    }
                    const wrapper = make("div");
                    wrapper.append(make("span", undefined, staffLabel(profile)));
                    const detail = (sensitive.date_of_birth ?? "no date on file") + " · " + sensitive.personal_phone;
                    wrapper.append(make("span", "zc-muted", " " + detail));
                    return wrapper;
                });
            })));
        }
        if (gates.manageStaff) {
            const host = make("div");
            children.push(make("p", "zc-muted", "Create an employment record for an existing staff account. The account's own permissions " +
                "are unchanged."));
            children.push(host);
            openEditor(host, [
                { name: "user_id", label: "User id", kind: "text", required: true },
                { name: "first_name", label: "First name", kind: "text", required: true },
                { name: "last_name", label: "Last name", kind: "text", required: true },
                { name: "job_title", label: "Job title", kind: "text" },
                { name: "employee_number", label: "Employee number", kind: "text" },
                {
                    name: "category",
                    label: "Category",
                    kind: "select",
                    options: [
                        { value: "academic", label: "Academic" },
                        { value: "non_academic", label: "Non-academic" },
                    ],
                },
            ], "Add staff record", (values) => mutate(ENROLLMENT + "/staff-directory", {
                method: "POST",
                body: {
                    user_id: stringValue(values, "user_id"),
                    first_name: stringValue(values, "first_name"),
                    last_name: stringValue(values, "last_name"),
                    job_title: stringValue(values, "job_title"),
                    employee_number: stringValue(values, "employee_number"),
                    category: stringValue(values, "category"),
                },
            }));
        }
        return section("Staff", children, "zc-people-staff");
    }
    function render() {
        const panels = [];
        const showStudents = focus === "" || focus === "students";
        const showGuardians = focus === "" || focus === "guardians";
        const showStaff = focus === "" || focus === "staff";
        if (showStudents && gates.viewStudents) {
            panels.push(studentsSection());
        }
        if (showGuardians && gates.viewGuardians) {
            panels.push(guardiansSection());
        }
        if (showStaff && gates.viewStaff) {
            panels.push(staffSection());
        }
        if (gates.viewDocuments) {
            const panel = documentsPanel();
            if (panel !== null) {
                panels.push(panel);
            }
        }
        if (panels.length === 0) {
            panels.push(section("People", [make("p", "zc-empty", "No People capabilities are available to your account.")]));
        }
        bodyElement.replaceChildren(...panels);
        if (tabs !== null) {
            if (focus !== "") {
                // A focused workspace has nothing to switch between.
                tabs.hidden = true;
                return;
            }
            // The sub-navigation lists only the sections the caller can actually read; the server still
            // decides every read, so a hidden tab grants nothing.
            const availability = {
                students: gates.viewStudents,
                guardians: gates.viewGuardians,
                staff: gates.viewStaff,
            };
            let shown = 0;
            for (const link of tabs.querySelectorAll("[data-people-tab]")) {
                const key = link.dataset.peopleTab ?? "";
                const available = availability[key] === true;
                link.hidden = !available;
                if (available) {
                    shown += 1;
                }
            }
            tabs.hidden = shown === 0;
        }
    }
    void reload();
}
