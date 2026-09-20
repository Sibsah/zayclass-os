// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.
/**
 * The school-admin academic configuration screen.
 *
 * It is progressive enhancement only. The server renders the frame and the API is the boundary; this
 * module reads the school's own structure, renders it as generic structural concepts - sessions,
 * terms, departments, classes, arms, progression, subjects, offerings, assignments and enrollment -
 * and wires the create, update and non-destructive retire/revoke operations. It holds no authorization
 * logic: hiding a control is a usability choice and the API enforces every permission independently
 * (AGENTS.md section 6, docs/architecture/05-AUTHORIZATION.md).
 *
 * It never persists a credential, never writes server data with innerHTML, and never names a class,
 * phase, subject, department or grade boundary: the school defines its own structure and this module
 * only labels the structural concepts.
 */
import { clearAlert, setAlert } from "./dom.js";
import { apiFetch } from "./http.js";
import { armsByClass, can, formatDateRange, indexByName, liveOnly, lookupName, offeringLabel, personLabel, studentLabel, termsForSession, } from "./academics-model.js";
const ACADEMICS = "/api/v1/academics";
const ENROLLMENT = "/api/v1/enrollment";
const PERMISSIONS = {
    structure: "academics.view_structure",
    session: "academics.manage_session_and_term",
    schoolClass: "academics.manage_class",
    subject: "academics.manage_subject",
    department: "academics.manage_department",
    assignTeacher: "academics.assign_teacher",
    viewStudents: "enrollment.view_student_list",
    createStudent: "enrollment.create_student",
    withdrawStudent: "enrollment.withdraw_student",
    promoteStudents: "enrollment.promote_students",
};
const OUTCOMES = [
    { value: "promoted", label: "Promoted" },
    { value: "repeated", label: "Repeated" },
    { value: "transferred", label: "Transferred" },
    { value: "withdrawn", label: "Withdrawn" },
    { value: "graduated", label: "Graduated" },
];
function emptyState() {
    return {
        departments: [],
        sessions: [],
        terms: [],
        classes: [],
        arms: [],
        progressions: [],
        subjects: [],
        offerings: [],
        teacherAssignments: [],
        classTeacherAssignments: [],
        students: [],
        staff: [],
        enrollments: [],
    };
}
/** Read a named array out of an API object without trusting its element types. */
function readList(data, key) {
    if (data === null || typeof data !== "object") {
        return [];
    }
    const value = data[key];
    if (!Array.isArray(value)) {
        return [];
    }
    return value;
}
function failureMessage(status) {
    switch (status) {
        case 401:
            return "Your session has ended. Sign in again to continue.";
        case 403:
            return "You do not have access to that action.";
        case 404:
            return "That item is no longer available. Reload the page to see the current state.";
        case 409:
            return "That change conflicts with the current state. Reload and try again.";
        case 422:
            return "Check the details you entered and try again.";
        case 429:
            return "Too many attempts. Please wait a moment and try again.";
        default:
            return status >= 500
                ? "Something went wrong on our side. Please try again."
                : "We could not complete that action. Please try again.";
    }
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
function emptyNote(message) {
    return make("p", "zc-empty", message);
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
function section(title, children) {
    const wrapper = make("section", "zc-section");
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
            td.append(cell);
            tr.append(td);
        }
        tbody.append(tr);
    }
    table.append(thead, tbody);
    wrapper.append(table);
    return wrapper;
}
function optionsFor(items, idOf, labelOf, emptyLabel) {
    const options = [];
    if (emptyLabel !== undefined) {
        options.push({ value: "", label: emptyLabel });
    }
    for (const item of items) {
        options.push({ value: idOf(item), label: labelOf(item) });
    }
    return options;
}
function replaceSelectOptions(select, options) {
    select.replaceChildren();
    for (const option of options) {
        const element = document.createElement("option");
        element.value = option.value;
        element.textContent = option.label;
        select.append(element);
    }
}
function linkArmSelect(classSelect, armSelect, grouped, emptyLabel) {
    const refresh = () => {
        const chosen = grouped[classSelect.value] ?? [];
        const options = [{ value: "", label: emptyLabel }];
        for (const arm of chosen) {
            options.push({ value: arm.id, label: arm.name });
        }
        replaceSelectOptions(armSelect, options);
    };
    classSelect.addEventListener("change", refresh);
    refresh();
}
let fieldSequence = 0;
function buildForm(fields, submitLabel) {
    const form = document.createElement("form");
    form.className = "zc-form zc-inline-form";
    const controls = {};
    for (const field of fields) {
        const wrapper = make("div", "zc-field");
        const id = "zc-af-" + String(fieldSequence);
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
            replaceSelectOptions(select, field.options ?? []);
            select.value = field.value ?? "";
            control = select;
        }
        else {
            const input = document.createElement("input");
            input.className = "zc-input";
            input.type = field.kind;
            if (field.required === true) {
                input.required = true;
            }
            input.value = field.value ?? "";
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
            if (control instanceof HTMLInputElement && control.type === "checkbox") {
                values[name] = control.checked;
            }
            else {
                values[name] = control.value;
            }
        }
        return values;
    };
    return { form, controls, read };
}
function stringValue(values, key) {
    const value = values[key];
    return typeof value === "string" ? value : "";
}
function boolValue(values, key) {
    return values[key] === true;
}
function statusLabel(value) {
    const trimmed = value.trim();
    if (trimmed === "") {
        return "Unknown";
    }
    const words = trimmed.replace(/_/g, " ");
    return words.charAt(0).toUpperCase() + words.slice(1);
}
export function initAcademics(config, permissions) {
    const found = document.querySelector("[data-academics]");
    if (found === null) {
        return;
    }
    const root = found;
    // A focused workspace renders one concept only. The focus is presentation: the API still authorizes
    // every read and write, so a page that omits a section grants nothing by omitting it.
    const focus = root.dataset.academicsFocus ?? "";
    const body = root.querySelector("[data-academics-body]");
    const loading = root.querySelector("[data-academics-loading]");
    if (body === null) {
        return;
    }
    const bodyElement = body;
    const alertBox = document.getElementById("zc-academics-alert");
    const loginPath = config.loginPath ?? "/login";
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
        const focusTarget = built.form.querySelector("input, select");
        focusTarget?.focus();
    }
    async function mutate(url, options) {
        try {
            const result = await apiFetch(url, options);
            if (result.ok) {
                return await reload();
            }
            if (result.status === 401) {
                sessionExpired();
                return false;
            }
            setAlert(alertBox, failureMessage(result.status), "error");
            return false;
        }
        catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            return false;
        }
    }
    async function reload() {
        try {
            const overview = await apiFetch(ACADEMICS + "/overview");
            if (overview.status === 401) {
                sessionExpired();
                return false;
            }
            if (!overview.ok || overview.data === null || typeof overview.data !== "object") {
                setAlert(alertBox, failureMessage(overview.status), "error");
                if (loading !== null) {
                    loading.hidden = true;
                }
                return false;
            }
            const data = overview.data;
            state.sessions = readList(data, "sessions");
            state.departments = readList(data, "departments");
            state.classes = readList(data, "classes");
            state.arms = readList(data, "arms");
            state.subjects = readList(data, "subjects");
            state.progressions = readList(data, "progressions");
            const termLists = await Promise.all(state.sessions.map((session) => apiFetch(ACADEMICS + "/sessions/" + encodeURIComponent(session.id) + "/terms").then((result) => (result.ok ? readList(result.data, "terms") : []))));
            state.terms = termLists.flat();
            const [offerings, teacher, classTeacher, students, staff, enrollments] = await Promise.all([
                apiFetch(ACADEMICS + "/offerings"),
                apiFetch(ACADEMICS + "/teacher-assignments"),
                apiFetch(ACADEMICS + "/class-teacher-assignments"),
                apiFetch(ENROLLMENT + "/students"),
                apiFetch(ENROLLMENT + "/staff"),
                apiFetch(ENROLLMENT + "/enrollments"),
            ]);
            state.offerings = offerings.ok ? readList(offerings.data, "offerings") : [];
            state.teacherAssignments = teacher.ok
                ? readList(teacher.data, "teacher_assignments")
                : [];
            state.classTeacherAssignments = classTeacher.ok
                ? readList(classTeacher.data, "class_teacher_assignments")
                : [];
            state.students = students.ok ? readList(students.data, "students") : [];
            state.staff = staff.ok ? readList(staff.data, "staff") : [];
            state.enrollments = enrollments.ok ? readList(enrollments.data, "enrollments") : [];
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
    function render() {
        const liveDepartments = liveOnly(state.departments);
        const liveSessions = liveOnly(state.sessions).sort((left, right) => left.starts_on.localeCompare(right.starts_on));
        const liveClasses = liveOnly(state.classes).sort((left, right) => left.order_index - right.order_index || left.name.localeCompare(right.name));
        const liveArms = liveOnly(state.arms);
        const liveSubjects = liveOnly(state.subjects);
        const liveOfferings = liveOnly(state.offerings);
        const liveProgressions = liveOnly(state.progressions);
        const groupedArms = armsByClass(liveArms);
        const departmentIndex = indexByName(liveDepartments, (item) => item.id, (item) => item.name);
        const classIndex = indexByName(liveClasses, (item) => item.id, (item) => item.name);
        const armIndex = indexByName(liveArms, (item) => item.id, (item) => item.name);
        const sessionIndex = indexByName(liveSessions, (item) => item.id, (item) => item.name);
        const termIndex = indexByName(liveOnly(state.terms), (item) => item.id, (item) => item.name);
        const subjectIndex = indexByName(liveSubjects, (item) => item.id, (item) => item.name);
        const staffIndex = indexByName(state.staff, (item) => item.id, (item) => personLabel(item.first_name, item.last_name, "Staff"));
        const studentIndex = indexByName(state.students, (item) => item.id, (item) => personLabel(item.first_name, item.last_name, "Student"));
        const offeringMap = {};
        for (const offering of liveOfferings) {
            offeringMap[offering.id] = offering;
        }
        const nameIndexes = {
            subjects: subjectIndex,
            classes: classIndex,
            arms: armIndex,
            sessions: sessionIndex,
            terms: termIndex,
            offerings: offeringMap,
            staff: staffIndex,
        };
        const manageDepartment = can(permissions, PERMISSIONS.department);
        const manageSession = can(permissions, PERMISSIONS.session);
        const manageClass = can(permissions, PERMISSIONS.schoolClass);
        const manageSubject = can(permissions, PERMISSIONS.subject);
        const assignTeacher = can(permissions, PERMISSIONS.assignTeacher);
        const viewStudents = can(permissions, PERMISSIONS.viewStudents);
        const createStudent = can(permissions, PERMISSIONS.createStudent);
        const withdrawStudent = can(permissions, PERMISSIONS.withdrawStudent);
        const promoteStudents = can(permissions, PERMISSIONS.promoteStudents);
        const departmentOptions = optionsFor(liveDepartments, (item) => item.id, (item) => item.name, "No department");
        const sessionOptions = optionsFor(liveSessions, (item) => item.id, (item) => item.name);
        const classOptions = optionsFor(liveClasses, (item) => item.id, (item) => item.name);
        const subjectOptions = optionsFor(liveSubjects, (item) => item.id, (item) => item.name + " (" + item.code + ")");
        const staffOptions = optionsFor(state.staff, (item) => item.id, (item) => personLabel(item.first_name, item.last_name, "Staff"));
        const studentOptions = optionsFor(state.students, (item) => item.id, (item) => studentLabel(item));
        const offeringOptions = optionsFor(liveOfferings, (item) => item.id, (item) => offeringLabel(item, nameIndexes));
        const termOptions = optionsFor(liveOnly(state.terms), (item) => item.id, (item) => item.name, "No specific term");
        const handleFailure = (message) => {
            setAlert(alertBox, message, "error");
            return false;
        };
        // Departments -------------------------------------------------------------------------------
        function departmentSection() {
            const rows = liveDepartments.map((department) => {
                const actions = make("div", "zc-actions");
                if (manageDepartment) {
                    actions.append(button("Edit", "quiet", () => openEditor(actions, [{ name: "name", label: "Department name", kind: "text", required: true, value: department.name }], "Save", (values) => mutate(ACADEMICS + "/departments/" + encodeURIComponent(department.id), {
                        method: "PATCH",
                        body: { name: stringValue(values, "name") },
                    }))), button("Retire", "danger", () => {
                        if (window.confirm("Retire this department? It is kept in history and stops being selectable.")) {
                            void mutate(ACADEMICS + "/departments/" + encodeURIComponent(department.id), {
                                method: "DELETE",
                            });
                        }
                    }));
                }
                return [department.name, actions];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No departments are defined yet."));
            }
            else {
                children.push(tableView(["Department", "Actions"], rows));
            }
            if (manageDepartment) {
                const built = buildForm([{ name: "name", label: "Department name", kind: "text", required: true }], "Add department");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    void mutate(ACADEMICS + "/departments", {
                        method: "POST",
                        body: { name: stringValue(built.read(), "name") },
                    });
                });
                children.push(built.form);
            }
            return section("Departments", children);
        }
        // Sessions and terms ------------------------------------------------------------------------
        function sessionBlock(session) {
            const block = make("div", "zc-subsection");
            const head = make("div", "zc-subsection__head");
            head.append(make("h3", "zc-subsection__title", session.name), make("p", "zc-muted", formatDateRange(session.starts_on, session.ends_on)));
            if (session.is_current) {
                head.append(make("span", "zc-tag", "Current"));
            }
            const actions = make("div", "zc-actions");
            if (manageSession) {
                actions.append(button("Edit", "quiet", () => openEditor(actions, [
                    { name: "name", label: "Session name", kind: "text", required: true, value: session.name },
                    { name: "starts_on", label: "Starts on", kind: "date", required: true, value: session.starts_on },
                    { name: "ends_on", label: "Ends on", kind: "date", required: true, value: session.ends_on },
                ], "Save session", (values) => mutate(ACADEMICS + "/sessions/" + encodeURIComponent(session.id), {
                    method: "PATCH",
                    body: {
                        name: stringValue(values, "name"),
                        starts_on: stringValue(values, "starts_on"),
                        ends_on: stringValue(values, "ends_on"),
                    },
                }))));
                if (!session.is_current) {
                    actions.append(button("Set current", "quiet", () => {
                        if (window.confirm("Make this the current session? Any other current session is cleared.")) {
                            void mutate(ACADEMICS + "/sessions/" + encodeURIComponent(session.id) + "/set-current", {
                                method: "POST",
                            });
                        }
                    }));
                }
                actions.append(button("Retire", "danger", () => {
                    if (window.confirm("Retire this session? A current session must have its marker cleared first.")) {
                        void mutate(ACADEMICS + "/sessions/" + encodeURIComponent(session.id), { method: "DELETE" });
                    }
                }));
            }
            head.append(actions);
            block.append(head);
            const terms = termsForSession(liveOnly(state.terms), session.id);
            if (terms.length === 0) {
                block.append(emptyNote("No terms are defined for this session."));
            }
            else {
                const rows = terms.map((term) => {
                    const termActions = make("div", "zc-actions");
                    if (manageSession) {
                        termActions.append(button("Edit", "quiet", () => openEditor(termActions, [
                            { name: "name", label: "Term name", kind: "text", required: true, value: term.name },
                            {
                                name: "order_index",
                                label: "Order",
                                kind: "number",
                                required: true,
                                value: String(term.order_index),
                            },
                            { name: "starts_on", label: "Starts on", kind: "date", required: true, value: term.starts_on },
                            { name: "ends_on", label: "Ends on", kind: "date", required: true, value: term.ends_on },
                        ], "Save term", (values) => mutate(ACADEMICS + "/terms/" + encodeURIComponent(term.id), {
                            method: "PATCH",
                            body: {
                                name: stringValue(values, "name"),
                                order_index: Number(stringValue(values, "order_index")),
                                starts_on: stringValue(values, "starts_on"),
                                ends_on: stringValue(values, "ends_on"),
                            },
                        }))), button("Retire", "danger", () => {
                            if (window.confirm("Retire this term?")) {
                                void mutate(ACADEMICS + "/terms/" + encodeURIComponent(term.id), { method: "DELETE" });
                            }
                        }));
                    }
                    return [term.name, formatDateRange(term.starts_on, term.ends_on), termActions];
                });
                block.append(tableView(["Term", "Period", "Actions"], rows));
            }
            if (manageSession) {
                const built = buildForm([
                    { name: "name", label: "Term name", kind: "text", required: true },
                    { name: "order_index", label: "Order", kind: "number", required: true },
                    { name: "starts_on", label: "Starts on", kind: "date", required: true },
                    { name: "ends_on", label: "Ends on", kind: "date", required: true },
                ], "Add term");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    void mutate(ACADEMICS + "/terms", {
                        method: "POST",
                        body: {
                            session_id: session.id,
                            name: stringValue(values, "name"),
                            order_index: Number(stringValue(values, "order_index")),
                            starts_on: stringValue(values, "starts_on"),
                            ends_on: stringValue(values, "ends_on"),
                        },
                    });
                });
                block.append(built.form);
            }
            return block;
        }
        function sessionSection() {
            const children = [];
            if (manageSession) {
                const built = buildForm([
                    { name: "name", label: "Session name", kind: "text", required: true },
                    { name: "starts_on", label: "Starts on", kind: "date", required: true },
                    { name: "ends_on", label: "Ends on", kind: "date", required: true },
                    { name: "is_current", label: "Make this the current session", kind: "checkbox" },
                ], "Add session");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    void mutate(ACADEMICS + "/sessions", {
                        method: "POST",
                        body: {
                            name: stringValue(values, "name"),
                            starts_on: stringValue(values, "starts_on"),
                            ends_on: stringValue(values, "ends_on"),
                            is_current: boolValue(values, "is_current"),
                        },
                    });
                });
                children.push(built.form);
            }
            if (liveSessions.length === 0) {
                children.push(emptyNote("No sessions are defined yet."));
            }
            else {
                for (const session of liveSessions) {
                    children.push(sessionBlock(session));
                }
            }
            return section("Sessions", children);
        }
        // Classes and arms --------------------------------------------------------------------------
        function classBlock(schoolClass) {
            const block = make("div", "zc-subsection");
            const head = make("div", "zc-subsection__head");
            const departmentName = lookupName(departmentIndex, schoolClass.department_id, "No department");
            head.append(make("h3", "zc-subsection__title", schoolClass.name), make("p", "zc-muted", "Order " + String(schoolClass.order_index) + " — " + departmentName));
            const actions = make("div", "zc-actions");
            if (manageClass) {
                actions.append(button("Edit", "quiet", () => openEditor(actions, [
                    { name: "name", label: "Class name", kind: "text", required: true, value: schoolClass.name },
                    {
                        name: "order_index",
                        label: "Order",
                        kind: "number",
                        required: true,
                        value: String(schoolClass.order_index),
                    },
                    {
                        name: "department_id",
                        label: "Department",
                        kind: "select",
                        options: departmentOptions,
                        value: schoolClass.department_id ?? "",
                    },
                ], "Save class", (values) => {
                    const departmentId = stringValue(values, "department_id");
                    const body = {
                        name: stringValue(values, "name"),
                        order_index: Number(stringValue(values, "order_index")),
                    };
                    if (departmentId === "") {
                        body.clear_department = true;
                    }
                    else {
                        body.department_id = departmentId;
                    }
                    return mutate(ACADEMICS + "/classes/" + encodeURIComponent(schoolClass.id), {
                        method: "PATCH",
                        body,
                    });
                })), button("Retire", "danger", () => {
                    if (window.confirm("Retire this class? Placement history that references it is kept.")) {
                        void mutate(ACADEMICS + "/classes/" + encodeURIComponent(schoolClass.id), { method: "DELETE" });
                    }
                }));
            }
            head.append(actions);
            block.append(head);
            const arms = groupedArms[schoolClass.id] ?? [];
            if (arms.length === 0) {
                block.append(emptyNote("No arms are defined for this class."));
            }
            else {
                const rows = arms.map((arm) => {
                    const armActions = make("div", "zc-actions");
                    if (manageClass) {
                        armActions.append(button("Edit", "quiet", () => openEditor(armActions, [{ name: "name", label: "Arm name", kind: "text", required: true, value: arm.name }], "Save arm", (values) => mutate(ACADEMICS + "/arms/" + encodeURIComponent(arm.id), {
                            method: "PATCH",
                            body: { name: stringValue(values, "name") },
                        }))), button("Retire", "danger", () => {
                            if (window.confirm("Retire this class arm?")) {
                                void mutate(ACADEMICS + "/arms/" + encodeURIComponent(arm.id), { method: "DELETE" });
                            }
                        }));
                    }
                    return [arm.name, armActions];
                });
                block.append(tableView(["Arm", "Actions"], rows));
            }
            if (manageClass) {
                const built = buildForm([{ name: "name", label: "Arm name", kind: "text", required: true }], "Add arm");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    void mutate(ACADEMICS + "/classes/" + encodeURIComponent(schoolClass.id) + "/arms", {
                        method: "POST",
                        body: { name: stringValue(built.read(), "name") },
                    });
                });
                block.append(built.form);
            }
            return block;
        }
        function classSection() {
            const children = [];
            if (manageClass) {
                const built = buildForm([
                    { name: "name", label: "Class name", kind: "text", required: true },
                    { name: "order_index", label: "Order", kind: "number", required: true },
                    { name: "department_id", label: "Department", kind: "select", options: departmentOptions },
                ], "Add class");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    const departmentId = stringValue(values, "department_id");
                    void mutate(ACADEMICS + "/classes", {
                        method: "POST",
                        body: {
                            name: stringValue(values, "name"),
                            order_index: Number(stringValue(values, "order_index")),
                            department_id: departmentId === "" ? null : departmentId,
                        },
                    });
                });
                children.push(built.form);
            }
            if (liveClasses.length === 0) {
                children.push(emptyNote("No classes are defined yet."));
            }
            else {
                for (const schoolClass of liveClasses) {
                    children.push(classBlock(schoolClass));
                }
            }
            return section("Classes and class arms", children);
        }
        // Progression -------------------------------------------------------------------------------
        function progressionSection() {
            const rows = liveProgressions.map((progression) => {
                const actions = make("div", "zc-actions");
                const target = progression.to_class_id === null ? "Graduates" : lookupName(classIndex, progression.to_class_id);
                if (manageClass) {
                    actions.append(button("Edit", "quiet", () => openEditor(actions, [
                        {
                            name: "to_class_id",
                            label: "Next class",
                            kind: "select",
                            options: optionsFor(liveClasses, (item) => item.id, (item) => item.name, "Graduates (no next class)"),
                            value: progression.to_class_id ?? "",
                        },
                    ], "Save progression", (values) => {
                        const targetId = stringValue(values, "to_class_id");
                        if (targetId === "") {
                            return mutate(ACADEMICS + "/progressions/" + encodeURIComponent(progression.id), {
                                method: "PATCH",
                                body: { clear_target: true },
                            });
                        }
                        return mutate(ACADEMICS + "/progressions/" + encodeURIComponent(progression.id), {
                            method: "PATCH",
                            body: { to_class_id: targetId },
                        });
                    })), button("Retire", "danger", () => {
                        if (window.confirm("Retire this progression edge?")) {
                            void mutate(ACADEMICS + "/progressions/" + encodeURIComponent(progression.id), {
                                method: "DELETE",
                            });
                        }
                    }));
                }
                return [lookupName(classIndex, progression.from_class_id), target, actions];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No progression edges are defined yet."));
            }
            else {
                children.push(tableView(["From class", "Next", "Actions"], rows));
            }
            if (manageClass) {
                const built = buildForm([
                    { name: "from_class_id", label: "From class", kind: "select", required: true, options: classOptions },
                    {
                        name: "to_class_id",
                        label: "Next class",
                        kind: "select",
                        options: optionsFor(liveClasses, (item) => item.id, (item) => item.name, "Graduates (no next class)"),
                    },
                ], "Add progression");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    const targetId = stringValue(values, "to_class_id");
                    void mutate(ACADEMICS + "/progressions", {
                        method: "POST",
                        body: {
                            from_class_id: stringValue(values, "from_class_id"),
                            to_class_id: targetId === "" ? null : targetId,
                        },
                    });
                });
                children.push(built.form);
            }
            return section("Progression", children);
        }
        // Subjects ----------------------------------------------------------------------------------
        function subjectSection() {
            const rows = liveSubjects.map((subject) => {
                const actions = make("div", "zc-actions");
                if (manageSubject) {
                    actions.append(button("Edit", "quiet", () => openEditor(actions, [
                        { name: "name", label: "Subject name", kind: "text", required: true, value: subject.name },
                        { name: "code", label: "Code", kind: "text", required: true, value: subject.code },
                    ], "Save subject", (values) => mutate(ACADEMICS + "/subjects/" + encodeURIComponent(subject.id), {
                        method: "PATCH",
                        body: { name: stringValue(values, "name"), code: stringValue(values, "code") },
                    }))), button("Retire", "danger", () => {
                        if (window.confirm("Retire this subject?")) {
                            void mutate(ACADEMICS + "/subjects/" + encodeURIComponent(subject.id), { method: "DELETE" });
                        }
                    }));
                }
                return [subject.name, subject.code, actions];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No subjects are defined yet."));
            }
            else {
                children.push(tableView(["Subject", "Code", "Actions"], rows));
            }
            if (manageSubject) {
                const built = buildForm([
                    { name: "name", label: "Subject name", kind: "text", required: true },
                    { name: "code", label: "Code", kind: "text", required: true },
                ], "Add subject");
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    void mutate(ACADEMICS + "/subjects", {
                        method: "POST",
                        body: { name: stringValue(values, "name"), code: stringValue(values, "code") },
                    });
                });
                children.push(built.form);
            }
            return section("Subjects", children);
        }
        // Offerings ---------------------------------------------------------------------------------
        function offeringSection() {
            const rows = liveOfferings.map((offering) => {
                const actions = make("div", "zc-actions");
                if (manageSubject) {
                    actions.append(button("Retire", "danger", () => {
                        if (window.confirm("Retire this offering?")) {
                            void mutate(ACADEMICS + "/offerings/" + encodeURIComponent(offering.id), { method: "DELETE" });
                        }
                    }));
                }
                return [
                    lookupName(subjectIndex, offering.subject_id, "Subject"),
                    lookupName(classIndex, offering.class_id, "Class"),
                    offering.arm_id === null ? "All arms" : lookupName(armIndex, offering.arm_id, "Arm"),
                    lookupName(sessionIndex, offering.session_id, "Session"),
                    actions,
                ];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No offerings are defined yet."));
            }
            else {
                children.push(tableView(["Subject", "Class", "Arm", "Session", "Actions"], rows));
            }
            if (manageSubject) {
                const built = buildForm([
                    { name: "subject_id", label: "Subject", kind: "select", required: true, options: subjectOptions },
                    { name: "class_id", label: "Class", kind: "select", required: true, options: classOptions },
                    { name: "arm_id", label: "Arm", kind: "select", options: [{ value: "", label: "All arms" }] },
                    { name: "session_id", label: "Session", kind: "select", required: true, options: sessionOptions },
                ], "Add offering");
                const classSelect = built.controls["class_id"];
                const armSelect = built.controls["arm_id"];
                if (classSelect instanceof HTMLSelectElement && armSelect instanceof HTMLSelectElement) {
                    linkArmSelect(classSelect, armSelect, groupedArms, "All arms");
                }
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    const armId = stringValue(values, "arm_id");
                    void mutate(ACADEMICS + "/offerings", {
                        method: "POST",
                        body: {
                            subject_id: stringValue(values, "subject_id"),
                            class_id: stringValue(values, "class_id"),
                            arm_id: armId === "" ? null : armId,
                            session_id: stringValue(values, "session_id"),
                        },
                    });
                });
                children.push(built.form);
            }
            return section("Offerings", children);
        }
        // Teacher assignments -----------------------------------------------------------------------
        function teacherAssignmentSection() {
            const liveAssignments = state.teacherAssignments.filter((item) => item.revoked_at === null);
            const rows = liveAssignments.map((assignment) => {
                const actions = make("div", "zc-actions");
                if (assignTeacher) {
                    actions.append(button("Revoke", "danger", () => openEditor(actions, [{ name: "reason", label: "Reason", kind: "text" }], "Revoke", (values) => {
                        if (!window.confirm("Revoke this teaching assignment?")) {
                            return Promise.resolve(false);
                        }
                        return mutate(ACADEMICS + "/teacher-assignments/" + encodeURIComponent(assignment.id), {
                            method: "DELETE",
                            body: { reason: stringValue(values, "reason") },
                        });
                    })));
                }
                return [
                    lookupName(staffIndex, assignment.staff_id, "Staff"),
                    offeringLabel(offeringMap[assignment.offering_id] ?? offeringFallback(assignment.offering_id), nameIndexes),
                    assignment.term_id === null ? "Whole session" : lookupName(termIndex, assignment.term_id, "Term"),
                    actions,
                ];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No teaching assignments are recorded."));
            }
            else {
                children.push(tableView(["Staff", "Offering", "Term", "Actions"], rows));
            }
            if (assignTeacher) {
                if (state.staff.length === 0) {
                    children.push(emptyNote("No staff records exist yet. Staff records are managed in the people module, not here."));
                }
                else {
                    const built = buildForm([
                        { name: "staff_id", label: "Staff member", kind: "select", required: true, options: staffOptions },
                        { name: "offering_id", label: "Offering", kind: "select", required: true, options: offeringOptions },
                        { name: "term_id", label: "Term", kind: "select", options: termOptions },
                    ], "Assign teacher");
                    built.form.addEventListener("submit", (event) => {
                        event.preventDefault();
                        const values = built.read();
                        const termId = stringValue(values, "term_id");
                        void mutate(ACADEMICS + "/teacher-assignments", {
                            method: "POST",
                            body: {
                                staff_id: stringValue(values, "staff_id"),
                                offering_id: stringValue(values, "offering_id"),
                                term_id: termId === "" ? null : termId,
                            },
                        });
                    });
                    children.push(built.form);
                }
            }
            return section("Teaching assignments", children);
        }
        // Class-teacher assignments -----------------------------------------------------------------
        function classTeacherAssignmentSection() {
            const liveAssignments = state.classTeacherAssignments.filter((item) => item.revoked_at === null);
            const rows = liveAssignments.map((assignment) => {
                const actions = make("div", "zc-actions");
                if (assignTeacher) {
                    actions.append(button("Revoke", "danger", () => openEditor(actions, [{ name: "reason", label: "Reason", kind: "text" }], "Revoke", (values) => {
                        if (!window.confirm("Revoke this class-teacher assignment?")) {
                            return Promise.resolve(false);
                        }
                        return mutate(ACADEMICS + "/class-teacher-assignments/" + encodeURIComponent(assignment.id), { method: "DELETE", body: { reason: stringValue(values, "reason") } });
                    })));
                }
                return [
                    lookupName(staffIndex, assignment.staff_id, "Staff"),
                    lookupName(classIndex, assignment.class_id, "Class"),
                    assignment.arm_id === null ? "All arms" : lookupName(armIndex, assignment.arm_id, "Arm"),
                    lookupName(sessionIndex, assignment.session_id, "Session"),
                    actions,
                ];
            });
            const children = [];
            if (rows.length === 0) {
                children.push(emptyNote("No class-teacher assignments are recorded."));
            }
            else {
                children.push(tableView(["Staff", "Class", "Arm", "Session", "Actions"], rows));
            }
            if (assignTeacher) {
                if (state.staff.length === 0) {
                    children.push(emptyNote("No staff records exist yet. Staff records are managed in the people module, not here."));
                }
                else {
                    const built = buildForm([
                        { name: "staff_id", label: "Staff member", kind: "select", required: true, options: staffOptions },
                        { name: "class_id", label: "Class", kind: "select", required: true, options: classOptions },
                        { name: "arm_id", label: "Arm", kind: "select", options: [{ value: "", label: "All arms" }] },
                        { name: "session_id", label: "Session", kind: "select", required: true, options: sessionOptions },
                    ], "Assign class teacher");
                    const classSelect = built.controls["class_id"];
                    const armSelect = built.controls["arm_id"];
                    if (classSelect instanceof HTMLSelectElement && armSelect instanceof HTMLSelectElement) {
                        linkArmSelect(classSelect, armSelect, groupedArms, "All arms");
                    }
                    built.form.addEventListener("submit", (event) => {
                        event.preventDefault();
                        const values = built.read();
                        const armId = stringValue(values, "arm_id");
                        void mutate(ACADEMICS + "/class-teacher-assignments", {
                            method: "POST",
                            body: {
                                staff_id: stringValue(values, "staff_id"),
                                class_id: stringValue(values, "class_id"),
                                arm_id: armId === "" ? null : armId,
                                session_id: stringValue(values, "session_id"),
                            },
                        });
                    });
                    children.push(built.form);
                }
            }
            return section("Class-teacher assignments", children);
        }
        // Enrollment --------------------------------------------------------------------------------
        function enrollmentSection() {
            const children = [];
            const studentRows = state.students.map((student) => [
                student.admission_number,
                personLabel(student.first_name, student.last_name, "Student"),
                statusLabel(student.status),
            ]);
            children.push(make("h3", "zc-subsection__title", "Students"));
            if (!viewStudents) {
                children.push(emptyNote("You do not have access to the student list."));
            }
            else if (studentRows.length === 0) {
                children.push(emptyNote("No student records exist yet. Student records are managed in the people module, not here."));
            }
            else {
                children.push(tableView(["Admission number", "Name", "Status"], studentRows));
            }
            const staffRows = state.staff.map((profile) => [
                personLabel(profile.first_name, profile.last_name, "Staff"),
                lookupName(departmentIndex, profile.department_id, "No department"),
                statusLabel(profile.employment_status),
            ]);
            children.push(make("h3", "zc-subsection__title", "Staff"));
            if (staffRows.length === 0) {
                children.push(emptyNote("No staff records exist yet. Staff records are managed in the people module, not here."));
            }
            else {
                children.push(tableView(["Name", "Department", "Employment"], staffRows));
            }
            if (createStudent && viewStudents && state.students.length > 0) {
                const built = buildForm([
                    { name: "student_id", label: "Student", kind: "select", required: true, options: studentOptions },
                    { name: "session_id", label: "Session", kind: "select", required: true, options: sessionOptions },
                    { name: "class_id", label: "Class", kind: "select", required: true, options: classOptions },
                    { name: "arm_id", label: "Arm", kind: "select", options: [{ value: "", label: "No arm" }] },
                    { name: "enrolled_on", label: "Enrolled on", kind: "date", required: true },
                ], "Enrol student");
                const classSelect = built.controls["class_id"];
                const armSelect = built.controls["arm_id"];
                if (classSelect instanceof HTMLSelectElement && armSelect instanceof HTMLSelectElement) {
                    linkArmSelect(classSelect, armSelect, groupedArms, "No arm");
                }
                built.form.addEventListener("submit", (event) => {
                    event.preventDefault();
                    const values = built.read();
                    const armId = stringValue(values, "arm_id");
                    void mutate(ENROLLMENT + "/enrollments", {
                        method: "POST",
                        body: {
                            student_id: stringValue(values, "student_id"),
                            session_id: stringValue(values, "session_id"),
                            class_id: stringValue(values, "class_id"),
                            enrolled_on: stringValue(values, "enrolled_on"),
                            arm_id: armId === "" ? null : armId,
                        },
                    });
                });
                children.push(built.form);
            }
            else if (createStudent && viewStudents && state.students.length === 0) {
                children.push(emptyNote("A student must exist before they can be enrolled."));
            }
            const enrollmentRows = state.enrollments.map((enrollment) => {
                const actions = make("div", "zc-actions");
                if (enrollment.status === "active") {
                    if (withdrawStudent) {
                        actions.append(button("Withdraw", "danger", () => openEditor(actions, [{ name: "reason", label: "Reason", kind: "text", required: true }], "Withdraw", (values) => {
                            const reason = stringValue(values, "reason").trim();
                            if (reason === "") {
                                return Promise.resolve(handleFailure("A typed reason is required to withdraw a student."));
                            }
                            if (!window.confirm("Withdraw this student from the school?")) {
                                return Promise.resolve(false);
                            }
                            return mutate(ENROLLMENT + "/enrollments/" + encodeURIComponent(enrollment.id) + "/withdraw", { method: "POST", body: { reason } });
                        })));
                    }
                    if (promoteStudents) {
                        actions.append(button("Record outcome", "quiet", () => openEditor(actions, [
                            { name: "outcome", label: "Outcome", kind: "select", required: true, options: OUTCOMES },
                            {
                                name: "to_session_id",
                                label: "Target session",
                                kind: "select",
                                options: optionsFor(liveSessions, (item) => item.id, (item) => item.name, "Not applicable"),
                            },
                            {
                                name: "to_class_id",
                                label: "Target class",
                                kind: "select",
                                options: optionsFor(liveClasses, (item) => item.id, (item) => item.name, "Use the progression edge"),
                            },
                            { name: "note", label: "Note", kind: "text" },
                        ], "Record outcome", (values) => {
                            const outcome = stringValue(values, "outcome");
                            const toSessionId = stringValue(values, "to_session_id");
                            if ((outcome === "promoted" || outcome === "repeated") && toSessionId === "") {
                                return Promise.resolve(handleFailure("A target session is required to promote or repeat a student."));
                            }
                            const toClassId = stringValue(values, "to_class_id");
                            return mutate(ENROLLMENT + "/promotions", {
                                method: "POST",
                                body: {
                                    decisions: [
                                        {
                                            enrollment_id: enrollment.id,
                                            outcome,
                                            to_session_id: toSessionId === "" ? null : toSessionId,
                                            to_class_id: toClassId === "" ? null : toClassId,
                                            note: stringValue(values, "note"),
                                        },
                                    ],
                                },
                            });
                        })));
                    }
                }
                return [
                    lookupName(studentIndex, enrollment.student_id, "Student"),
                    lookupName(sessionIndex, enrollment.session_id, "Session"),
                    lookupName(classIndex, enrollment.class_id, "Class"),
                    enrollment.arm_id === null ? "No arm" : lookupName(armIndex, enrollment.arm_id, "Arm"),
                    statusLabel(enrollment.status),
                    enrollment.enrolled_on,
                    actions,
                ];
            });
            children.push(make("h3", "zc-subsection__title", "Enrollments"));
            if (enrollmentRows.length === 0) {
                children.push(emptyNote("No enrollments are recorded yet."));
            }
            else {
                children.push(tableView(["Student", "Session", "Class", "Arm", "Status", "Enrolled on", "Actions"], enrollmentRows));
            }
            return section("Enrollment", children);
        }
        // A focused workspace renders only its own section. Progression belongs with classes and offerings
        // with subjects, and both teacher-assignment surfaces belong with teaching assignments, so a
        // focus that owns a dependent surface keeps it. No focus renders everything, unchanged.
        const focusAll = focus === "";
        const show = (key) => focusAll || focus === key;
        const sections = [];
        if (show("departments"))
            sections.push(departmentSection());
        if (show("sessions"))
            sections.push(sessionSection());
        if (show("classes"))
            sections.push(classSection(), progressionSection());
        if (show("subjects"))
            sections.push(subjectSection(), offeringSection());
        if (show("teaching-assignments")) {
            sections.push(teacherAssignmentSection(), classTeacherAssignmentSection());
        }
        if (focusAll)
            sections.push(enrollmentSection());
        bodyElement.replaceChildren(...sections);
    }
    void reload();
}
/** A stand-in offering for a dangling reference, so a row can always be named rather than crash. */
function offeringFallback(offeringId) {
    return {
        id: offeringId,
        subject_id: "",
        class_id: "",
        arm_id: null,
        session_id: "",
        is_archived: false,
    };
}
