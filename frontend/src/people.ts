// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The People screen: student, guardian and staff management for a bound school.
 *
 * The server renders the frame; this module fills it from the enrollment and document APIs and wires
 * interactions. It holds no authorization logic: every gate below is a convenience that hides a
 * control, and the API re-checks the permission, the object and the tenant on every call. It writes
 * with ``textContent`` only, never persists a credential, and never reads client storage.
 */

import {
  armsByClass,
  liveOnly,
  type AcademicSession,
  type ClassArm,
  type Enrollment,
  type SchoolClass,
  type StaffProfile,
  type Student,
} from "./academics-model.js";
import { clearAlert, setAlert } from "./dom.js";
import { mutationFailureMessage } from "./errors.js";
import { apiFetch, type ApiOptions } from "./http.js";
import { createSensitiveClient } from "./step-up.js";
import {
  documentSizeLabel,
  documentSubjectLabel,
  guardianLabel,
  importSummary,
  peopleGates,
  personKindLabel,
  staffLabel,
  studentLabel,
  supervisionAssignmentLabel,
  teachingAssignmentLabel,
  type DelegableRole,
  type GuardianRecord,
  type ImportPreview,
  type PersonDocumentView,
  type PersonKind,
  type StaffSupervisionAssignment,
  type StaffTeachingAssignment,
} from "./people-model.js";
import type { BootstrapConfig } from "./bootstrap.js";

const ENROLLMENT = "/api/v1/enrollment";
const DOCUMENTS = "/api/v1/documents";
// The bound school's authorized academic configuration, read to populate the placement selectors. A
// selector only ever offers the school's own live sessions, classes and arms; the server re-checks the
// placement targets on write, so a browser cannot name another school's configuration as authority.
const ACADEMICS = "/api/v1/academics";

// The portrait intake the enrollment domain accepts. The server re-checks the actual bytes; this list
// only spares the user an obviously-wrong pick, and CSV is deliberately absent - photos and imports are
// different jobs with different controls.
const PHOTO_TYPES: readonly string[] = ["image/png", "image/jpeg", "image/webp"];
const MAX_PHOTO_BYTES = 5 * 1024 * 1024;

/** A requested placement: the session/class (and optional arm) an enrollment is created against. */
interface PlacementInput {
  sessionId: string;
  classId: string;
  armId: string | null;
  enrolledOn: string;
}

interface WorkspaceState {
  students: Student[];
  guardians: GuardianRecord[];
  staff: StaffProfile[];
  children: Student[];
  documents: PersonDocumentView[];
  subject: { kind: PersonKind; id: string; label: string } | null;
  sensitive: Record<string, { date_of_birth: string | null; personal_phone: string }>;
  preview: ImportPreview | null;
  previewCsv: string;
  photoStudent: Student | null;
  photoUrl: string | null;
  sessions: AcademicSession[];
  classes: SchoolClass[];
  arms: ClassArm[];
  enrollments: Enrollment[];
  placementStudent: Student | null;
  delegableRoles: DelegableRole[];
  issuedInvitation: { email: string; token: string; claimUrl: string; delivery: string } | null;
  staffPhotoProfile: StaffProfile | null;
  staffPhotoUrl: string | null;
  assignmentsStaff: StaffProfile | null;
  assignmentsLoading: boolean;
  teachingAssignments: StaffTeachingAssignment[];
  supervisionAssignments: StaffSupervisionAssignment[];
}

function emptyState(): WorkspaceState {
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
    photoStudent: null,
    photoUrl: null,
    sessions: [],
    classes: [],
    arms: [],
    enrollments: [],
    placementStudent: null,
    delegableRoles: [],
    issuedInvitation: null,
    staffPhotoProfile: null,
    staffPhotoUrl: null,
    assignmentsStaff: null,
    assignmentsLoading: false,
    teachingAssignments: [],
    supervisionAssignments: [],
  };
}

function readList<T>(data: unknown, key: string): T[] {
  if (data === null || typeof data !== "object") {
    return [];
  }
  const value = (data as Record<string, unknown>)[key];
  return Array.isArray(value) ? (value as T[]) : [];
}

function make(tag: string, className?: string, text?: string): HTMLElement {
  const element = document.createElement(tag);
  if (className !== undefined) {
    element.className = className;
  }
  if (text !== undefined) {
    element.textContent = text;
  }
  return element;
}

function button(
  label: string,
  variant: "primary" | "quiet" | "danger",
  onClick: () => void,
): HTMLButtonElement {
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

function section(title: string, children: readonly (Node | string)[], id?: string): HTMLElement {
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

/**
 * Turn the server's honest delivery state into a sentence the issuer can act on. A submission is not a
 * delivery (ADR-0020), so only DELIVERED claims arrival; every lesser state tells the issuer to share
 * the link themselves.
 */
function deliveryMessage(delivery: string, email: string): string {
  switch (delivery) {
    case "delivered":
      return "The invitation email was delivered to " + email + ".";
    case "provider_accepted":
      return (
        "The email provider accepted the invitation for " + email + "; delivery is not yet confirmed."
      );
    case "submitted":
      return (
        "The invitation email was submitted to " +
        email +
        ", but a submission is not a delivery. Share the link below if it does not arrive."
      );
    case "failed":
      return (
        "The invitation was created, but the email could not be sent to " +
        email +
        ". Share the link below yourself."
      );
    default:
      return "The invitation was created for " + email + ". Share the link below.";
  }
}

/** A click-to-share link the issuer opens in their own WhatsApp; the server sends nothing. */
function whatsappShareUrl(claimUrl: string): string {
  const text =
    "You have been invited to join our school. Open this link to set up your staff account: " +
    claimUrl;
  return "https://wa.me/?text=" + encodeURIComponent(text);
}

type TableCell = Node | string | readonly Node[];

function tableView(
  headers: readonly string[],
  rows: readonly (readonly TableCell[])[],
): HTMLElement {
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
      } else {
        td.append(cell as Node | string);
      }
      tr.append(td);
    }
    tbody.append(tr);
  }
  table.append(thead, tbody);
  wrapper.append(table);
  return wrapper;
}

interface FieldSpec {
  name: string;
  label: string;
  kind: "text" | "date" | "select" | "file" | "textarea" | "note";
  required?: boolean;
  options?: readonly { value: string; label: string }[];
  accept?: string;
}

type FormValues = Record<string, string | File | null>;

interface BuiltForm {
  form: HTMLFormElement;
  controls: Record<string, HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>;
  read: () => FormValues;
}

let fieldSequence = 0;

function buildForm(fields: readonly FieldSpec[], submitLabel: string): BuiltForm {
  const form = document.createElement("form");
  form.className = "zc-form zc-inline-form";
  const controls: Record<string, HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement> = {};
  for (const field of fields) {
    if (field.kind === "note") {
      // A note is a heading, not a control: it groups the fields that follow it without producing a
      // value, so the placement block reads as its own section inside the flat form.
      form.append(make("p", "zc-field-note", field.label));
      continue;
    }
    const wrapper = make("div", "zc-field");
    const id = "zc-ppl-" + String(fieldSequence);
    fieldSequence += 1;
    const label = document.createElement("label");
    label.className = "zc-label";
    label.htmlFor = id;
    label.textContent = field.label;
    wrapper.append(label);
    let control: HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement;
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
    } else if (field.kind === "textarea") {
      const textarea = document.createElement("textarea");
      textarea.className = "zc-input";
      textarea.rows = 6;
      control = textarea;
    } else {
      const input = document.createElement("input");
      input.className = "zc-input";
      input.type = field.kind;
      if (field.kind === "file" && field.accept !== undefined) {
        input.accept = field.accept;
      }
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

  const read = (): FormValues => {
    const values: FormValues = {};
    for (const [name, control] of Object.entries(controls)) {
      if (control instanceof HTMLInputElement && control.type === "file") {
        values[name] = control.files !== null && control.files.length > 0 ? control.files[0] ?? null : null;
      } else {
        values[name] = control.value;
      }
    }
    return values;
  };

  return { form, controls, read };
}

/** Turn rows into the option list a select renders, optionally with a leading blank choice. */
function optionsFor<T>(
  items: readonly T[],
  idOf: (item: T) => string,
  labelOf: (item: T) => string,
  emptyLabel?: string,
): { value: string; label: string }[] {
  const options: { value: string; label: string }[] = [];
  if (emptyLabel !== undefined) {
    options.push({ value: "", label: emptyLabel });
  }
  for (const item of items) {
    options.push({ value: idOf(item), label: labelOf(item) });
  }
  return options;
}

function replaceSelectOptions(
  select: HTMLSelectElement,
  options: readonly { value: string; label: string }[],
): void {
  select.replaceChildren();
  for (const option of options) {
    const element = document.createElement("option");
    element.value = option.value;
    element.textContent = option.label;
    select.append(element);
  }
}

/** Constrain the arm choices to the chosen class, so a browser cannot pair a class with a foreign arm. */
function linkArmSelect(
  classSelect: HTMLSelectElement,
  armSelect: HTMLSelectElement,
  grouped: Record<string, ClassArm[]>,
  emptyLabel: string,
): void {
  const refresh = (): void => {
    const chosen = grouped[classSelect.value] ?? [];
    const options: { value: string; label: string }[] = [{ value: "", label: emptyLabel }];
    for (const arm of chosen) {
      options.push({ value: arm.id, label: arm.name });
    }
    replaceSelectOptions(armSelect, options);
  };
  classSelect.addEventListener("change", refresh);
  refresh();
}

function stringValue(values: FormValues, key: string): string {
  const value = values[key];
  return typeof value === "string" ? value.trim() : "";
}

/** The first selected file of a field, or null when nothing usable was chosen. */
function fileValue(values: FormValues, key: string): File | null {
  const value = values[key];
  return value instanceof File ? value : null;
}

/** A client-side complaint about a chosen portrait, for the user's benefit only.
 *
 * The server re-checks the actual bytes, so this never decides safety: it just spares the user an
 * upload that is obviously the wrong kind. CSV and other non-image types are refused here so the
 * photo control can never be used as a disguised bulk import.
 */
function photoComplaint(file: File): string | null {
  if (!PHOTO_TYPES.includes(file.type)) {
    return "Choose a PNG, JPEG or WebP image, not a CSV or another file type.";
  }
  if (file.size > MAX_PHOTO_BYTES) {
    return "That image is larger than 5 MB. Choose a smaller photo.";
  }
  return null;
}

/** A created-or-listed student payload, when it carries the identifier and name the profile needs. */
function readStudent(data: unknown): Student | null {
  if (data === null || typeof data !== "object") {
    return null;
  }
  const record = data as Record<string, unknown>;
  return typeof record.id === "string" && typeof record.admission_number === "string"
    ? (record as unknown as Student)
    : null;
}

/** One or two initials for the fallback avatar, so a student with no portrait is still recognisable. */
function studentInitials(student: Student): string {
  const first = student.first_name.trim().charAt(0);
  const last = student.last_name.trim().charAt(0);
  const initials = (first + last).trim();
  return initials === "" ? "?" : initials;
}

export function initPeople(config: BootstrapConfig, permissions: unknown): void {
  const found = document.querySelector<HTMLElement>("[data-people]");
  if (found === null) {
    return;
  }
  const root: HTMLElement = found;
  // A focused workspace shows one concept only. The focus is presentation: the API still authorizes
  // every read and write, so a page that hides a section grants nothing by hiding it.
  const focus = root.dataset.peopleFocus ?? "";
  const body = root.querySelector<HTMLElement>("[data-people-body]");
  const loading = root.querySelector<HTMLElement>("[data-people-loading]");
  if (body === null) {
    return;
  }
  const bodyElement: HTMLElement = body;
  const alertBox = document.getElementById("zc-people-alert");
  const tabs = document.querySelector<HTMLElement>("[data-people-tabs]");
  const loginPath = config.loginPath ?? "/login";
  const gates = peopleGates(permissions);
  const state = emptyState();
  const sensitive = createSensitiveClient(config);

  function sessionExpired(): void {
    window.location.assign(loginPath);
  }

  function openEditor(
    host: HTMLElement,
    fields: readonly FieldSpec[],
    submitLabel: string,
    onSubmit: (values: FormValues) => Promise<boolean>,
    enhance?: (built: BuiltForm) => void,
  ): void {
    const built = buildForm(fields, submitLabel);
    if (enhance !== undefined) {
      enhance(built);
    }
    built.form.append(button("Cancel", "quiet", () => render()));
    built.form.addEventListener("submit", (event) => {
      event.preventDefault();
      void onSubmit(built.read());
    });
    host.replaceChildren(built.form);
    built.form.querySelector<HTMLElement>("input, select, textarea")?.focus();
  }

  async function reload(): Promise<boolean> {
    try {
      // A focused workspace reads only what its section needs. Guardians still read the student list
      // because linking a child to a guardian is part of the guardian experience.
      const wantStudents = focus === "" || focus === "students" || focus === "guardians";
      const wantGuardians = focus === "" || focus === "guardians";
      const wantStaff = focus === "" || focus === "staff";
      // The placement selectors and the "not yet enrolled" state are read from the bound school's own
      // academic configuration. They are only needed where a student can be placed, and a caller who
      // cannot read the structure simply gets no selectors rather than an error.
      const wantPlacement = wantStudents && gates.createStudent;
      const wantRoles = gates.manageStaff && gates.assignRoles;
      const [students, guardians, staff, overview, enrollments, roles] = await Promise.all([
        wantStudents ? apiFetch(ENROLLMENT + "/students") : Promise.resolve(null),
        gates.viewGuardians && wantGuardians
          ? apiFetch(ENROLLMENT + "/guardians")
          : Promise.resolve(null),
        gates.viewStaff && wantStaff
          ? apiFetch(ENROLLMENT + "/staff-directory")
          : Promise.resolve(null),
        wantPlacement ? apiFetch(ACADEMICS + "/overview") : Promise.resolve(null),
        wantStudents ? apiFetch(ENROLLMENT + "/enrollments") : Promise.resolve(null),
        wantRoles ? apiFetch(ENROLLMENT + "/staff/responsibilities/roles") : Promise.resolve(null),
      ]);
      if (students !== null && students.status === 401) {
        sessionExpired();
        return false;
      }
      state.students = students !== null && students.ok ? readList<Student>(students.data, "students") : [];
      state.guardians =
        guardians !== null && guardians.ok
          ? readList<GuardianRecord>(guardians.data, "guardians")
          : [];
      state.staff =
        staff !== null && staff.ok ? readList<StaffProfile>(staff.data, "staff") : [];
      state.sessions =
        overview !== null && overview.ok ? readList<AcademicSession>(overview.data, "sessions") : [];
      state.classes =
        overview !== null && overview.ok ? readList<SchoolClass>(overview.data, "classes") : [];
      state.arms =
        overview !== null && overview.ok ? readList<ClassArm>(overview.data, "arms") : [];
      state.enrollments =
        enrollments !== null && enrollments.ok
          ? readList<Enrollment>(enrollments.data, "enrollments")
          : [];
      state.delegableRoles =
        roles !== null && roles.ok ? readList<DelegableRole>(roles.data, "roles") : [];
      clearAlert(alertBox);
      render();
      if (loading !== null) {
        loading.hidden = true;
      }
      bodyElement.hidden = false;
      return true;
    } catch {
      setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
      if (loading !== null) {
        loading.hidden = true;
      }
      return false;
    }
  }

  async function mutate(url: string, options: ApiOptions, onSuccess?: () => void): Promise<boolean> {
    try {
      // A sensitive write confirms one current authenticator code if the server demands fresh auth,
      // then replays this exact request. A denial, a conflict or a validation complaint is returned
      // untouched and shown as itself, never collapsed into "you do not have capabilities".
      const result = await sensitive.sensitiveFetch(url, options);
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
      setAlert(
        alertBox,
        mutationFailureMessage(
          result.status,
          result.data,
          "The action could not be completed. Please try again.",
        ),
        "error",
      );
      return false;
    } catch {
      setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
      return false;
    }
  }

  function failureMessage(status: number, data: unknown): string {
    return mutationFailureMessage(
      status,
      data,
      "The action could not be completed. Please try again.",
    );
  }

  async function loadDocuments(kind: PersonKind, id: string, label: string): Promise<void> {
    state.subject = { kind, id, label };
    render();
    try {
      const result = await apiFetch(
        DOCUMENTS + "/person?subject_kind=" + kind + "&subject_id=" + encodeURIComponent(id),
      );
      if (result.status === 401) {
        sessionExpired();
        return;
      }
      state.documents = result.ok ? readList<PersonDocumentView>(result.data, "documents") : [];
    } catch {
      state.documents = [];
    }
    render();
  }

  function documentsPanel(): HTMLElement | null {
    const subject = state.subject;
    if (subject === null) {
      return null;
    }
    const children: (Node | string)[] = [
      make("p", "zc-muted", personKindLabel(subject.kind) + ": " + subject.label),
    ];
    if (state.documents.length === 0) {
      children.push(make("p", "zc-empty", "No active documents are held for this person."));
    } else {
      children.push(
        tableView(
          ["Title", "Type", "Size", "Classification", ""],
          state.documents.map((document) => {
            const actions: Node[] = [];
            if (gates.viewDocuments) {
              actions.push(
                button("Open", "quiet", () => {
                  void (async () => {
                    const result = await apiFetch(
                      DOCUMENTS + "/person/" + encodeURIComponent(document.id) + "/download",
                    );
                    const url =
                      result.ok && result.data !== null && typeof result.data === "object"
                        ? (result.data as { url?: unknown }).url
                        : undefined;
                    if (typeof url === "string") {
                      window.open(url, "_blank", "noopener");
                    } else {
                      setAlert(alertBox, "The document reference could not be created.", "error");
                    }
                  })();
                }),
              );
            }
            if (gates.manageDocuments) {
              actions.push(
                button("Revoke", "danger", () => {
                  const reason = window.prompt("Reason for revoking access to this document:");
                  if (reason === null || reason.trim() === "") {
                    return;
                  }
                  void mutate(
                    DOCUMENTS + "/person/" + encodeURIComponent(document.id) + "/revoke",
                    { method: "POST", body: { reason: reason.trim() } },
                    () => {
                      state.documents = state.documents.filter((item) => item.id !== document.id);
                    },
                  );
                }),
              );
            }
            return [
              document.title,
              documentSubjectLabel(document),
              documentSizeLabel(document.size_bytes),
              document.classification,
              actions,
            ];
          }),
        ),
      );
    }
    if (gates.manageDocuments) {
      const host = make("div");
      children.push(host);
      openEditor(
        host,
        [
          { name: "title", label: "Document title", kind: "text", required: true },
          { name: "category", label: "Category", kind: "text" },
          { name: "reason", label: "Reason", kind: "text", required: true },
          { name: "file", label: "File (PDF, PNG or JPEG)", kind: "file", required: true },
        ],
        "Attach document",
        async (values) => {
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
        },
      );
    }
    children.push(button("Close document panel", "quiet", () => {
      state.subject = null;
      state.documents = [];
      render();
    }));
    return section("Documents", children);
  }

  function photoUrlFor(studentId: string): string {
    return ENROLLMENT + "/students/" + encodeURIComponent(studentId) + "/photo?v=" + String(Date.now());
  }

  /**
   * Attach a portrait to the canonical student, through the one authorized photo service.
   *
   * This is the only path that writes a student photograph on this screen: registration, the profile
   * panel and an after-create retry all reach it, so there is never a second image field, a duplicate
   * student or an ID-card-only photograph. It returns whether the upload succeeded; the caller decides
   * the words, because a failure after a successful create has to say so without undoing the student.
   */
  async function uploadStudentPhoto(student: Student, file: File): Promise<boolean> {
    const formData = new FormData();
    formData.append("file", file);
    try {
      const result = await sensitive.sensitiveFetch(
        ENROLLMENT + "/students/" + encodeURIComponent(student.id) + "/photo",
        { method: "POST", formData },
      );
      if (result.ok) {
        return true;
      }
      if (result.status === 401) {
        sessionExpired();
        return false;
      }
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That photo was not accepted."),
        "error",
      );
      return false;
    } catch {
      setAlert(alertBox, "The server could not be reached. The photo was not uploaded.", "error");
      return false;
    }
  }

  /** A small portrait with a safe initials fallback, so a missing photo never leaves a broken image. */
  function studentAvatar(student: Student): HTMLElement {
    const wrap = make("span", "zc-student-avatar");
    const image = document.createElement("img");
    image.alt = "";
    image.src = photoUrlFor(student.id);
    const fallback = make("span", "zc-student-avatar__fallback", studentInitials(student));
    fallback.hidden = true;
    image.addEventListener("error", () => {
      image.hidden = true;
      fallback.hidden = false;
    });
    wrap.append(image, fallback);
    return wrap;
  }

  function openPhoto(student: Student): void {
    state.photoStudent = student;
    state.photoUrl = photoUrlFor(student.id);
    clearAlert(alertBox);
    render();
  }

  function closePhoto(): void {
    state.photoStudent = null;
    state.photoUrl = null;
  }

  /**
   * The student's photograph, kept deliberately apart from the CSV import.
   *
   * A portrait is one student's own private image, uploaded through a plain mobile image picker and
   * streamed back only by an authorized read; a CSV import is a bulk batch of records. They share no
   * control and no vocabulary. The chosen file is checked for type and size for the user's benefit, but
   * the server decodes and re-encodes the actual bytes, so a renamed or polyglot file is still refused.
   */
  function photoPanel(student: Student): HTMLElement {
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "A single portrait for this student. PNG, JPEG or WebP, up to 5 MB. To add many students at " +
          "once, use Import students instead.",
      ),
    ];

    const preview = document.createElement("img");
    preview.className = "zc-photo-preview";
    preview.width = 160;
    preview.height = 160;
    preview.alt = "Current photo of " + studentLabel(student);
    preview.addEventListener("error", () => {
      preview.hidden = true;
    });
    if (state.photoUrl !== null) {
      preview.src = state.photoUrl;
    } else {
      preview.hidden = true;
    }
    children.push(preview);

    const fileField = make("div", "zc-field") as HTMLDivElement;
    const fileId = "zc-photo-" + student.id;
    const fileLabel = make("label", "zc-label", "Upload photo");
    (fileLabel as HTMLLabelElement).htmlFor = fileId;
    preview.addEventListener("load", () => {
      preview.hidden = false;
      fileLabel.textContent = "Change photo";
    });
    const file = document.createElement("input");
    file.className = "zc-input";
    file.type = "file";
    file.id = fileId;
    file.accept = "image/png,image/jpeg,image/webp";
    fileField.append(fileLabel, file);
    children.push(fileField);

    const selectedNote = make("p", "zc-muted");
    selectedNote.hidden = true;
    children.push(selectedNote);

    file.addEventListener("change", () => {
      const selected = file.files !== null && file.files.length > 0 ? file.files[0] ?? null : null;
      if (selected === null) {
        selectedNote.hidden = true;
        return;
      }
      const complaint = photoComplaint(selected);
      if (complaint !== null) {
        setAlert(alertBox, complaint, "error");
        file.value = "";
        selectedNote.hidden = true;
        return;
      }
      clearAlert(alertBox);
      selectedNote.textContent =
        "Selected: " + selected.name + " (" + String(Math.max(1, Math.round(selected.size / 1024))) + " KB)";
      selectedNote.hidden = false;
    });

    const save = button("Save photo", "primary", () => {
      const selected = file.files !== null && file.files.length > 0 ? file.files[0] ?? null : null;
      if (selected === null) {
        setAlert(alertBox, "Choose an image first.", "error");
        return;
      }
      const complaint = photoComplaint(selected);
      if (complaint !== null) {
        setAlert(alertBox, complaint, "error");
        return;
      }
      void (async () => {
        save.disabled = true;
        const ok = await uploadStudentPhoto(student, selected);
        save.disabled = false;
        if (ok) {
          clearAlert(alertBox);
          state.photoUrl = photoUrlFor(student.id);
          render();
        }
      })();
    });
    children.push(save);
    children.push(
      button("Close photo panel", "quiet", () => {
        closePhoto();
        render();
      }),
    );
    return section("Student photo", children, "zc-people-photo");
  }

  /** The session the school marks current, or null. Placement defaults to it but never depends on it. */
  function currentSession(): AcademicSession | null {
    for (const session of liveOnly(state.sessions)) {
      if (session.is_current) {
        return session;
      }
    }
    return null;
  }

  function classNameFor(id: string): string {
    for (const schoolClass of liveOnly(state.classes)) {
      if (schoolClass.id === id) {
        return schoolClass.name;
      }
    }
    return "";
  }

  function armNameFor(id: string | null): string {
    if (id === null) {
      return "";
    }
    for (const arm of liveOnly(state.arms)) {
      if (arm.id === id) {
        return arm.name;
      }
    }
    return "";
  }

  /**
   * The student's active placement in the current session, or null, derived from enrollments.
   *
   * It is read from the session-scoped enrollment rows, never from a column on the student, so a
   * student placed in a later session keeps the earlier placement rather than overwriting it.
   */
  function placementFor(studentId: string): Enrollment | null {
    const session = currentSession();
    if (session === null) {
      return null;
    }
    for (const enrollment of state.enrollments) {
      if (
        enrollment.student_id === studentId &&
        enrollment.session_id === session.id &&
        enrollment.status === "active"
      ) {
        return enrollment;
      }
    }
    return null;
  }

  function placementLabel(studentId: string): string {
    const enrollment = placementFor(studentId);
    if (enrollment === null) {
      return "Not yet enrolled";
    }
    const parts = [classNameFor(enrollment.class_id), armNameFor(enrollment.arm_id)].filter(
      (part) => part !== "",
    );
    return parts.length === 0 ? "Placed" : parts.join(" · ");
  }

  /** Record a placement by creating the canonical enrollment for the student in a session. */
  async function enrollStudent(student: Student, placement: PlacementInput): Promise<boolean> {
    const enrolledOn =
      placement.enrolledOn !== ""
        ? placement.enrolledOn
        : (student.admission_date ?? new Date().toISOString().slice(0, 10));
    try {
      const result = await sensitive.sensitiveFetch(ENROLLMENT + "/enrollments", {
        method: "POST",
        body: {
          student_id: student.id,
          session_id: placement.sessionId,
          class_id: placement.classId,
          arm_id: placement.armId,
          enrolled_on: enrolledOn,
        },
      });
      if (result.ok) {
        return true;
      }
      if (result.status === 401) {
        sessionExpired();
        return false;
      }
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That placement could not be recorded."),
        "error",
      );
      return false;
    } catch {
      setAlert(alertBox, "The server could not be reached. The placement was not recorded.", "error");
      return false;
    }
  }

  function openPlacement(student: Student): void {
    state.placementStudent = student;
    clearAlert(alertBox);
    render();
  }

  function closePlacement(): void {
    state.placementStudent = null;
  }

  /**
   * The academic placement control: place a student into a session and class (and optional arm) by
   * creating an enrollment.
   *
   * It is deliberately separate from registration, so a student exists before placement where the
   * canonical rules allow it, and a failed or deferred placement later targets the same student rather
   * than creating another. The selectors offer only the bound school's live configuration; the server
   * re-checks the targets, so the browser is never the authority on session, class or arm.
   */
  function placementPanel(student: Student): HTMLElement {
    const liveSessions = liveOnly(state.sessions).sort((left, right) =>
      left.starts_on.localeCompare(right.starts_on),
    );
    const liveClasses = liveOnly(state.classes).sort(
      (left, right) => left.order_index - right.order_index || left.name.localeCompare(right.name),
    );
    const groupedArms = armsByClass(liveOnly(state.arms));
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "Placement is recorded as an enrollment for a session, so a later session is added rather than " +
          "overwriting this one. Class and arm names are the school's own configuration.",
      ),
    ];
    const close = button("Close placement", "quiet", () => {
      closePlacement();
      render();
    });
    if (liveSessions.length === 0 || liveClasses.length === 0) {
      children.push(
        make(
          "p",
          "zc-empty",
          "This school has no live session and class yet. Set them up in Academics, then place the " +
            "student here.",
        ),
      );
      children.push(close);
      return section("Academic placement", children, "zc-people-placement");
    }
    const built = buildForm(
      [
        {
          name: "session_id",
          label: "Session",
          kind: "select",
          required: true,
          options: optionsFor(
            liveSessions,
            (item) => item.id,
            (item) => item.name,
          ),
        },
        {
          name: "class_id",
          label: "Class",
          kind: "select",
          required: true,
          options: optionsFor(
            liveClasses,
            (item) => item.id,
            (item) => item.name,
            "Choose a class",
          ),
        },
        {
          name: "arm_id",
          label: "Arm / stream (optional)",
          kind: "select",
          options: [{ value: "", label: "No arm" }],
        },
      ],
      "Save placement",
    );
    const sessionSelect = built.controls["session_id"];
    const classSelect = built.controls["class_id"];
    const armSelect = built.controls["arm_id"];
    if (classSelect instanceof HTMLSelectElement && armSelect instanceof HTMLSelectElement) {
      linkArmSelect(classSelect, armSelect, groupedArms, "No arm");
    }
    const defaultSession = currentSession();
    if (sessionSelect instanceof HTMLSelectElement && defaultSession !== null) {
      sessionSelect.value = defaultSession.id;
    }
    built.form.addEventListener("submit", (event) => {
      event.preventDefault();
      const values = built.read();
      const sessionId = stringValue(values, "session_id");
      const classId = stringValue(values, "class_id");
      if (sessionId === "" || classId === "") {
        setAlert(alertBox, "Choose both a session and a class, or close this panel.", "error");
        return;
      }
      const armId = stringValue(values, "arm_id");
      void (async () => {
        const ok = await enrollStudent(student, {
          sessionId,
          classId,
          armId: armId === "" ? null : armId,
          enrolledOn: "",
        });
        if (ok) {
          state.placementStudent = null;
          clearAlert(alertBox);
          await reload();
        }
      })();
    });
    children.push(built.form);
    children.push(close);
    return section("Academic placement", children, "zc-people-placement");
  }

  /**
   * Create a student, then record the optional academic placement and attach the optional photograph.
   *
   * The writes stay separate because that is the secure existing architecture: identity is one validated
   * record, placement is a session-scoped enrollment, and the portrait is its own authorized
   * private-image operation. The ordering matters for the owner: a failed create never attempts a
   * placement or a photo (there would be no student to attach them to); a failed placement or photo
   * never deletes or duplicates the student that was already created - each opens its own control on
   * that same record, so a retry targets it rather than creating a second student.
   */
  async function createStudent(
    body: Record<string, string>,
    photoFile: File | null,
    placement: PlacementInput | null,
  ): Promise<boolean> {
    clearAlert(alertBox);
    if (photoFile !== null) {
      const complaint = photoComplaint(photoFile);
      if (complaint !== null) {
        setAlert(alertBox, complaint, "error");
        return false;
      }
    }
    let created: Student | null = null;
    try {
      const result = await sensitive.sensitiveFetch(ENROLLMENT + "/students", {
        method: "POST",
        body,
      });
      if (!result.ok) {
        if (result.status === 401) {
          sessionExpired();
          return false;
        }
        setAlert(
          alertBox,
          mutationFailureMessage(result.status, result.data, "That student could not be created."),
          "error",
        );
        return false;
      }
      created = readStudent(result.data);
    } catch {
      setAlert(alertBox, "The server could not be reached. The student was not created.", "error");
      return false;
    }
    if (created === null) {
      setAlert(
        alertBox,
        "The student was created, but the saved record could not be read. Reload the page to see it.",
        "error",
      );
      await reload();
      return false;
    }
    // Identity now exists. Placement and portrait are independent follow-ups against that same record;
    // neither can delete it, and a failure opens its own retry control rather than re-registering.
    const placementOk = placement === null || (await enrollStudent(created, placement));
    const photoOk = photoFile === null || (await uploadStudentPhoto(created, photoFile));
    if (!placementOk) {
      state.placementStudent = created;
    }
    if (!photoOk) {
      state.photoStudent = created;
      state.photoUrl = photoUrlFor(created.id);
    }
    await reload();
    if (!placementOk || !photoOk) {
      const misses: string[] = [];
      if (!placementOk) {
        misses.push("the academic placement could not be recorded");
      }
      if (!photoOk) {
        misses.push("the photo could not be uploaded");
      }
      setAlert(
        alertBox,
        studentLabel(created) +
          " was created, but " +
          misses.join(" and ") +
          ". Use the control below to try again.",
        "error",
      );
    }
    return true;
  }

  function studentsSection(): HTMLElement {
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "Students belong to the school, and their placement is recorded per session rather than on " +
          "the person.",
      ),
    ];
    if (state.students.length === 0) {
      children.push(make("p", "zc-empty", "No students are recorded yet."));
    } else {
      children.push(
        tableView(
          ["Admission number", "Name", "Placement", "Gender", "Status", ""],
          state.students.map((student) => {
            const actions: Node[] = [];
            if (gates.editStudent) {
              actions.push(
                button("Edit name", "quiet", () => {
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
                }),
              );
            }
            if (gates.viewDocuments) {
              actions.push(
                button("Documents", "quiet", () => {
                  void loadDocuments("student", student.id, studentLabel(student));
                }),
              );
            }
            if (gates.editStudent) {
              actions.push(
                button("Photo", "quiet", () => {
                  openPhoto(student);
                }),
              );
            }
            if (gates.createStudent) {
              // Placement authority is the same codename as enrolling a student, so the control that
              // offers a later placement is shown exactly when the caller may record one.
              actions.push(
                button(
                  placementFor(student.id) === null ? "Place" : "Change placement",
                  "quiet",
                  () => {
                    openPlacement(student);
                  },
                ),
              );
            }
            actions.push(
              button("ID card", "quiet", () => {
                const path = config.studentCardPath ?? "/app/students/card/";
                window.location.assign(path + "?student=" + encodeURIComponent(student.id));
              }),
            );
            const nameCell = make("span", "zc-student-cell");
            nameCell.append(
              studentAvatar(student),
              make("span", "zc-student-cell__name", studentLabel(student)),
            );
            return [
              student.admission_number,
              nameCell,
              placementLabel(student.id),
              student.gender === "" ? "—" : student.gender,
              student.status,
              actions,
            ];
          }),
        ),
      );
    }
    if (state.photoStudent !== null) {
      children.push(photoPanel(state.photoStudent));
    }
    if (state.placementStudent !== null) {
      children.push(placementPanel(state.placementStudent));
    }
    if (gates.createStudent) {
      const host = make("div");
      children.push(host);
      const placementSessions = liveOnly(state.sessions).sort((left, right) =>
        left.starts_on.localeCompare(right.starts_on),
      );
      const placementClasses = liveOnly(state.classes).sort(
        (left, right) => left.order_index - right.order_index || left.name.localeCompare(right.name),
      );
      openEditor(
        host,
        [
          { name: "admission_number", label: "Admission number", kind: "text", required: true },
          { name: "first_name", label: "First name", kind: "text", required: true },
          { name: "middle_name", label: "Middle name", kind: "text" },
          { name: "last_name", label: "Last name", kind: "text", required: true },
          { name: "gender", label: "Gender", kind: "text" },
          { name: "date_of_birth", label: "Date of birth", kind: "date", required: true },
          { name: "admission_date", label: "Admission date", kind: "date" },
          {
            name: "photo",
            label: "Student photo (optional)",
            kind: "file",
            accept: "image/png,image/jpeg,image/webp",
          },
          { name: "placement_note", label: "Academic placement", kind: "note" },
          {
            name: "placement_hint",
            label:
              "Optional at registration - the student can be placed later. The school's own sessions, " +
              "classes and arms are offered; a later session adds a placement rather than replacing one.",
            kind: "note",
          },
          {
            name: "session_id",
            label: "Session",
            kind: "select",
            options: optionsFor(
              placementSessions,
              (item) => item.id,
              (item) => item.name,
              "Not yet - add placement later",
            ),
          },
          {
            name: "class_id",
            label: "Class",
            kind: "select",
            options: optionsFor(
              placementClasses,
              (item) => item.id,
              (item) => item.name,
              "Choose a class",
            ),
          },
          {
            name: "arm_id",
            label: "Arm / stream (optional)",
            kind: "select",
            options: [{ value: "", label: "No arm" }],
          },
        ],
        "Add student",
        (values) => {
          const body: Record<string, string> = {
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
          const sessionId = stringValue(values, "session_id");
          const classId = stringValue(values, "class_id");
          if ((sessionId === "") !== (classId === "")) {
            setAlert(
              alertBox,
              "Choose both a session and a class for placement, or leave both empty to add placement later.",
              "error",
            );
            return Promise.resolve(false);
          }
          const placement: PlacementInput | null =
            sessionId === "" || classId === ""
              ? null
              : {
                  sessionId,
                  classId,
                  armId: stringValue(values, "arm_id") === "" ? null : stringValue(values, "arm_id"),
                  enrolledOn: admitted,
                };
          return createStudent(body, fileValue(values, "photo"), placement);
        },
        (built) => {
          const classSelect = built.controls["class_id"];
          const armSelect = built.controls["arm_id"];
          if (classSelect instanceof HTMLSelectElement && armSelect instanceof HTMLSelectElement) {
            linkArmSelect(classSelect, armSelect, armsByClass(liveOnly(state.arms)), "No arm");
          }
          const sessionSelect = built.controls["session_id"];
          const defaultSession = currentSession();
          if (sessionSelect instanceof HTMLSelectElement && defaultSession !== null) {
            sessionSelect.value = defaultSession.id;
          }
        },
      );
    }
    if (gates.importStudents || gates.exportStudents) {
      children.push(importExportPanel());
    }
    return section("Students", children, "zc-people-students");
  }

  function importExportPanel(): HTMLElement {
    const children: (Node | string)[] = [];
    if (gates.importStudents) {
      const host = make("div");
      children.push(
        make(
          "p",
          "zc-muted",
          "Bulk student import through CSV, separate from a student's photograph. Paste the CSV rows, " +
            "validate, preview, then confirm in one transaction. Nothing is written until you confirm.",
        ),
      );
      children.push(host);
      openEditor(
        host,
        [
          { name: "csv_text", label: "CSV rows", kind: "textarea", required: true },
          { name: "reason", label: "Reason", kind: "text" },
        ],
        "Validate",
        async (values) => {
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
              setAlert(alertBox, failureMessage(result.status, result.data), "error");
              return false;
            }
            const data = result.data;
            if (data === null || typeof data !== "object") {
              setAlert(alertBox, "The validation result could not be read.", "error");
              return false;
            }
            state.preview = data as ImportPreview;
            state.previewCsv = csvText;
            render();
            return true;
          } catch {
            setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            return false;
          }
        },
      );
      const preview = state.preview;
      if (preview !== null) {
        children.push(make("p", "zc-muted", importSummary(preview)));
        if (preview.errors.length > 0) {
          children.push(
            tableView(
              ["Line", "Problem"],
              preview.errors.map((error) => [String(error.line), error.message]),
            ),
          );
        } else if (preview.valid > 0) {
          children.push(button("Confirm import", "primary", () => {
            const reason = window.prompt("Reason for importing these students:");
            if (reason === null || reason.trim() === "") {
              return;
            }
            void mutate(
              ENROLLMENT + "/students/import/confirm",
              { method: "POST", body: { csv_text: state.previewCsv, reason: reason.trim() } },
              () => {
                state.preview = null;
              },
            );
          }));
        }
      }
    }
    if (gates.exportStudents) {
      children.push(
        button("Export students as CSV", "quiet", () => {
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
                setAlert(alertBox, failureMessage(result.status, result.data), "error");
                return;
              }
              const csv =
                result.data !== null && typeof result.data === "object"
                  ? (result.data as { csv?: unknown }).csv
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
            } catch {
              setAlert(alertBox, "The server could not be reached. Check your connection and try again.", "error");
            }
          })();
        }),
      );
    }
    return section("Import students (CSV)", children, "zc-people-import");
  }

  function guardiansSection(): HTMLElement {
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "A guardian reaches a child only through an explicit relationship. Contact data is shown only " +
          "to staff who hold the guardian-profile capability.",
      ),
    ];
    if (state.guardians.length === 0) {
      children.push(make("p", "zc-empty", "No guardian profiles are recorded yet."));
    } else {
      children.push(
        tableView(
          ["Name", "Phone", "Email", ""],
          state.guardians.map((guardian) => {
            const actions: Node[] = [];
            actions.push(
              button("Children", "quiet", () => {
                void (async () => {
                  try {
                    const result = await apiFetch(
                      ENROLLMENT + "/guardians/" + encodeURIComponent(guardian.id) + "/children",
                    );
                    state.children = result.ok ? readList<Student>(result.data, "students") : [];
                  } catch {
                    state.children = [];
                  }
                  selectedGuardian = guardian;
                  render();
                })();
              }),
            );
            if (gates.viewDocuments) {
              actions.push(
                button("Documents", "quiet", () => {
                  void loadDocuments("guardian", guardian.id, guardianLabel(guardian));
                }),
              );
            }
            return [guardianLabel(guardian), guardian.phone, guardian.email, actions];
          }),
        ),
      );
    }
    if (selectedGuardian !== null) {
      children.push(childrenPanel(selectedGuardian));
    }
    if (gates.manageGuardianProfile) {
      const host = make("div");
      children.push(host);
      openEditor(
        host,
        [
          { name: "full_name", label: "Full name", kind: "text", required: true },
          { name: "phone", label: "Phone", kind: "text" },
          { name: "email", label: "Email", kind: "text" },
          { name: "address", label: "Address", kind: "text" },
        ],
        "Add guardian",
        (values) =>
          mutate(ENROLLMENT + "/guardians/profiles", {
            method: "POST",
            body: {
              full_name: stringValue(values, "full_name"),
              phone: stringValue(values, "phone"),
              email: stringValue(values, "email"),
              address: stringValue(values, "address"),
            },
          }),
      );
    }
    return section("Guardians", children, "zc-people-guardians");
  }

  let selectedGuardian: GuardianRecord | null = null;

  function childrenPanel(guardian: GuardianRecord): HTMLElement {
    const children: (Node | string)[] = [
      make("p", "zc-muted", "Children linked to " + guardianLabel(guardian) + " by an active relationship."),
    ];
    if (state.children.length === 0) {
      children.push(make("p", "zc-empty", "No child is currently linked to this guardian."));
    } else {
      children.push(
        tableView(
          ["Admission number", "Name"],
          state.children.map((student) => [student.admission_number, studentLabel(student)]),
        ),
      );
    }
    if (gates.manageRelationship) {
      const host = make("div");
      children.push(host);
      openEditor(
        host,
        [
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
        ],
        "Link child",
        (values) =>
          mutate(ENROLLMENT + "/guardian-relationships", {
            method: "POST",
            body: {
              student_id: stringValue(values, "student_id"),
              guardian_id: guardian.id,
              relationship: stringValue(values, "relationship"),
              reason: stringValue(values, "reason"),
            },
          }),
      );
    }
    children.push(button("Close", "quiet", () => {
      selectedGuardian = null;
      state.children = [];
      render();
    }));
    return section("Guardian children", children);
  }

  function staffSection(): HTMLElement {
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "A staff member's job title and category describe their work. Neither is an authorization " +
          "control; capabilities come from the permissions assigned to the account.",
      ),
    ];
    if (state.staff.length === 0) {
      children.push(make("p", "zc-empty", "No staff employment records are recorded yet."));
    } else {
      children.push(
        tableView(
          ["Name", "Job title", "Category", "Status", ""],
          state.staff.map((profile) => {
            const actions: Node[] = [];
            if (gates.viewSensitiveStaff) {
              actions.push(
                button("Sensitive details", "quiet", () => {
                  void (async () => {
                    try {
                      const result = await apiFetch(
                        ENROLLMENT + "/staff-directory/" + encodeURIComponent(profile.id) + "/sensitive",
                      );
                      const data = result.ok ? result.data : null;
                      if (data !== null && typeof data === "object") {
                        const record = data as { date_of_birth?: unknown; personal_phone?: unknown };
                        state.sensitive[profile.id] = {
                          date_of_birth:
                            typeof record.date_of_birth === "string" ? record.date_of_birth : null,
                          personal_phone:
                            typeof record.personal_phone === "string" ? record.personal_phone : "",
                        };
                      } else {
                        setAlert(
                          alertBox,
                          mutationFailureMessage(
                            result.status,
                            result.data,
                            "Those sensitive details could not be loaded.",
                          ),
                          "error",
                        );
                      }
                    } catch {
                      setAlert(alertBox, "The server could not be reached.", "error");
                    }
                    render();
                  })();
                }),
              );
            }
            if (gates.viewDocuments) {
              actions.push(
                button("Documents", "quiet", () => {
                  void loadDocuments("staff", profile.id, staffLabel(profile));
                }),
              );
            }
            actions.push(
              button("Assignments", "quiet", () => {
                void loadAssignments(profile);
              }),
            );
            if (gates.manageStaff) {
              actions.push(
                button("Photo", "quiet", () => {
                  openStaffPhoto(profile);
                }),
              );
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
              const detail =
                (sensitive.date_of_birth ?? "no date on file") + " · " + sensitive.personal_phone;
              wrapper.append(make("span", "zc-muted", " " + detail));
              return wrapper;
            });
          }),
        ),
      );
    }
    if (gates.manageStaff) {
      children.push(
        make(
          "p",
          "zc-muted",
          "Invite a staff member by email. The invitation binds their account and employment record " +
            "to this school when they accept it; holding the invitation grants no access until then. " +
            "A job title describes their work and confers no authority - responsibilities come from " +
            "the roles you choose below.",
        ),
      );
      if (state.issuedInvitation !== null) {
        const issued = state.issuedInvitation;
        const note = make("div", "zc-field");
        note.append(
          make(
            "p",
            "zc-muted",
            "Invitation for " +
              issued.email +
              " issued. Nothing is granted until they accept. The link and code are shown once and " +
              "expire.",
          ),
        );
        note.append(make("p", "zc-muted", deliveryMessage(issued.delivery, issued.email)));
        if (issued.claimUrl !== "") {
          const share = make("a", "zc-button zc-button--quiet", "Share on WhatsApp");
          share.setAttribute("href", whatsappShareUrl(issued.claimUrl));
          share.setAttribute("target", "_blank");
          share.setAttribute("rel", "noopener");
          const shareRow = make("p", "zc-muted");
          shareRow.append(share);
          note.append(shareRow);
          // The link is the invitation the teacher opens. A plain <code> cannot be clicked, so the
          // link and the button are real anchors; the code below opens the same page with the token.
          const open = make("a", "zc-button zc-button--primary", "Open invitation link");
          open.setAttribute("href", issued.claimUrl);
          open.setAttribute("target", "_blank");
          open.setAttribute("rel", "noopener");
          const openRow = make("p", "zc-muted");
          openRow.append(open);
          const link = make("a", "zc-claim__link", issued.claimUrl);
          link.setAttribute("href", issued.claimUrl);
          const linkRow = make("p", "zc-claim__link-row");
          linkRow.append(link);
          note.append(make("p", "zc-muted", "Invitation link (click to open):"), linkRow);
          note.append(openRow);
          const codeLink = make("a");
          codeLink.setAttribute("href", issued.claimUrl);
          codeLink.append(make("code", undefined, issued.token));
          note.append(make("p", "zc-muted", "Or the code: "), codeLink);
        } else {
          note.append(
            make("p", "zc-muted", "Or the code: "),
            make("code", undefined, issued.token),
          );
        }

        note.append(
          button("Done", "quiet", () => {
            state.issuedInvitation = null;
            render();
          }),
        );
        children.push(note);
      } else {
        children.push(inviteStaffPanel());
      }
    }
    return section("Staff", children, "zc-people-staff");
  }

  /**
   * Invite a staff member. The person is named by email, never by a raw user id, and the
   * responsibilities are chosen from the roles the server confirms are inside the caller's ceiling.
   * The invitation grants nothing until the recipient accepts it and the server binds the account,
   * membership, employment record and role assignments in one transaction.
   */
  function inviteStaffPanel(): HTMLElement {
    const built = buildForm(
      [
        { name: "first_name", label: "First name", kind: "text", required: true },
        { name: "last_name", label: "Last name", kind: "text", required: true },
        { name: "recipient_email", label: "Email address", kind: "text", required: true },
        { name: "personal_phone", label: "Personal phone (optional, confidential)", kind: "text" },
        { name: "job_title", label: "Job title (descriptive only)", kind: "text" },
        {
          name: "category",
          label: "Category",
          kind: "select",
          options: [
            { value: "academic", label: "Academic" },
            { value: "non_academic", label: "Non-academic" },
          ],
        },
        { name: "employee_number", label: "Employee number (optional)", kind: "text" },
        {
          name: "initial_photo",
          label: "Initial photo (optional, PNG, JPEG or WebP)",
          kind: "file",
          accept: "image/png,image/jpeg,image/webp",
        },
        { name: "reason", label: "Reason", kind: "text", required: true },
      ],
      "Send invitation",
    );

    const submitButton = built.form.querySelector<HTMLButtonElement>("button[type=submit]");
    const roleBoxes: HTMLInputElement[] = [];
    if (gates.assignRoles) {
      const rolesField = make("div", "zc-field");
      rolesField.append(make("span", "zc-label", "Responsibilities"));
      if (state.delegableRoles.length === 0) {
        rolesField.append(
          make("p", "zc-muted", "No roles are within your delegation ceiling, so this invitation carries none."),
        );
      } else {
        for (const role of state.delegableRoles) {
          const wrapper = make("label", "zc-check");
          const box = document.createElement("input");
          box.type = "checkbox";
          box.value = role.id;
          roleBoxes.push(box);
          wrapper.append(box, make("span", undefined, role.name));
          rolesField.append(wrapper);
        }
      }
      if (submitButton !== null) {
        built.form.insertBefore(rolesField, submitButton);
      } else {
        built.form.append(rolesField);
      }
    } else {
      built.form.append(
        make("p", "zc-muted", "You cannot delegate responsibilities, so this invitation carries none."),
      );
    }

    built.form.append(button("Cancel", "quiet", () => render()));
    built.form.addEventListener("submit", (event) => {
      event.preventDefault();
      void submitInvitation(built, roleBoxes);
    });
    return section("Invite staff member", [built.form]);
  }

  async function submitInvitation(built: BuiltForm, roleBoxes: HTMLInputElement[]): Promise<void> {
    const values = built.read();
    const email = stringValue(values, "recipient_email");
    const file = fileValue(values, "initial_photo");
    if (file !== null) {
      const complaint = photoComplaint(file);
      if (complaint !== null) {
        setAlert(alertBox, complaint, "error");
        return;
      }
    }
    const body: Record<string, unknown> = {
      recipient_email: email,
      first_name: stringValue(values, "first_name"),
      last_name: stringValue(values, "last_name"),
      job_title: stringValue(values, "job_title"),
      category: stringValue(values, "category"),
      employee_number: stringValue(values, "employee_number"),
      personal_phone: stringValue(values, "personal_phone"),
      reason: stringValue(values, "reason"),
      role_ids: roleBoxes.filter((box) => box.checked).map((box) => box.value),
    };
    try {
      const result = await sensitive.sensitiveFetch(ENROLLMENT + "/staff/invitations", {
        method: "POST",
        body,
      });
      if (result.status === 401) {
        sessionExpired();
        return;
      }
      if (!result.ok) {
        setAlert(
          alertBox,
          mutationFailureMessage(result.status, result.data, "The invitation could not be issued."),
          "error",
        );
        return;
      }
      const data =
        result.data !== null && typeof result.data === "object"
          ? (result.data as Record<string, unknown>)
          : {};
      const invitationId = typeof data.invitation_id === "string" ? data.invitation_id : "";
      const token = typeof data.token === "string" ? data.token : "";
      const claimUrl = typeof data.claim_url === "string" ? data.claim_url : "";
      const delivery = typeof data.delivery_state === "string" ? data.delivery_state : "";
      let photoError: string | null = null;
      if (file !== null && invitationId !== "") {
        const formData = new FormData();
        formData.append("file", file);
        const photo = await sensitive.sensitiveFetch(
          ENROLLMENT + "/staff/invitations/" + encodeURIComponent(invitationId) + "/photo",
          { method: "POST", formData },
        );
        if (!photo.ok && photo.status !== 401) {
          photoError = mutationFailureMessage(
            photo.status,
            photo.data,
            "The invitation was issued, but the photo was not accepted.",
          );
        }
      }
      state.issuedInvitation = { email, token, claimUrl, delivery };
      await reload();
      if (photoError !== null) {
        setAlert(alertBox, photoError, "error");
      }
    } catch {
      setAlert(alertBox, "The server could not be reached. The invitation was not issued.", "error");
    }
  }

  function staffPhotoUrlFor(staffId: string): string {
    return ENROLLMENT + "/staff/" + encodeURIComponent(staffId) + "/photo?v=" + String(Date.now());
  }

  async function uploadStaffPhoto(profile: StaffProfile, file: File): Promise<boolean> {
    const formData = new FormData();
    formData.append("file", file);
    try {
      const result = await sensitive.sensitiveFetch(
        ENROLLMENT + "/staff/" + encodeURIComponent(profile.id) + "/photo",
        { method: "POST", formData },
      );
      if (result.ok) {
        return true;
      }
      if (result.status === 401) {
        sessionExpired();
        return false;
      }
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That photo was not accepted."),
        "error",
      );
      return false;
    } catch {
      setAlert(alertBox, "The server could not be reached. The photo was not uploaded.", "error");
      return false;
    }
  }

  function openStaffPhoto(profile: StaffProfile): void {
    state.staffPhotoProfile = profile;
    state.staffPhotoUrl = staffPhotoUrlFor(profile.id);
    clearAlert(alertBox);
    render();
  }

  /** The canonical staff portrait, written through the one authorized photo service. */
  function staffPhotoPanel(): HTMLElement | null {
    const profile = state.staffPhotoProfile;
    if (profile === null) {
      return null;
    }
    const children: (Node | string)[] = [
      make(
        "p",
        "zc-muted",
        "A single portrait for this staff member. PNG, JPEG or WebP, up to 5 MB. It is stored " +
          "private to this school and streamed back only by an authorized read.",
      ),
    ];

    const preview = document.createElement("img");
    preview.className = "zc-photo-preview";
    preview.width = 160;
    preview.height = 160;
    preview.alt = "Current photo of " + staffLabel(profile);
    preview.addEventListener("error", () => {
      preview.hidden = true;
    });
    if (state.staffPhotoUrl !== null) {
      preview.src = state.staffPhotoUrl;
    } else {
      preview.hidden = true;
    }
    children.push(preview);

    const fileField = make("div", "zc-field") as HTMLDivElement;
    const fileId = "zc-staff-photo-" + profile.id;
    const fileLabel = make("label", "zc-label", "Upload photo");
    (fileLabel as HTMLLabelElement).htmlFor = fileId;
    preview.addEventListener("load", () => {
      preview.hidden = false;
      fileLabel.textContent = "Change photo";
    });
    const file = document.createElement("input");
    file.className = "zc-input";
    file.type = "file";
    file.id = fileId;
    file.accept = "image/png,image/jpeg,image/webp";
    fileField.append(fileLabel, file);
    children.push(fileField);

    const save = button("Save photo", "primary", () => {
      const selected = file.files !== null && file.files.length > 0 ? file.files[0] ?? null : null;
      if (selected === null) {
        setAlert(alertBox, "Choose an image first.", "error");
        return;
      }
      const complaint = photoComplaint(selected);
      if (complaint !== null) {
        setAlert(alertBox, complaint, "error");
        return;
      }
      void (async () => {
        save.disabled = true;
        const ok = await uploadStaffPhoto(profile, selected);
        save.disabled = false;
        if (ok) {
          clearAlert(alertBox);
          state.staffPhotoUrl = staffPhotoUrlFor(profile.id);
          render();
        }
      })();
    });
    children.push(save);
    children.push(
      button("Close photo panel", "quiet", () => {
        state.staffPhotoProfile = null;
        state.staffPhotoUrl = null;
        render();
      }),
    );
    return section("Staff photo", children, "zc-people-staff-photo");
  }

  async function loadAssignments(profile: StaffProfile): Promise<void> {
    state.assignmentsStaff = profile;
    state.assignmentsLoading = true;
    state.teachingAssignments = [];
    state.supervisionAssignments = [];
    render();
    try {
      const result = await apiFetch(
        ENROLLMENT + "/staff/" + encodeURIComponent(profile.id) + "/assignments",
      );
      if (result.status === 401) {
        sessionExpired();
        return;
      }
      if (!result.ok) {
        setAlert(
          alertBox,
          mutationFailureMessage(result.status, result.data, "Those assignments could not be loaded."),
          "error",
        );
        state.assignmentsStaff = null;
      } else {
        const data =
          result.data !== null && typeof result.data === "object"
            ? (result.data as Record<string, unknown>)
            : {};
        state.teachingAssignments = Array.isArray(data.teaching)
          ? (data.teaching as StaffTeachingAssignment[])
          : [];
        state.supervisionAssignments = Array.isArray(data.supervision)
          ? (data.supervision as StaffSupervisionAssignment[])
          : [];
      }
    } catch {
      setAlert(alertBox, "The server could not be reached.", "error");
      state.assignmentsStaff = null;
    }
    state.assignmentsLoading = false;
    render();
  }

  /**
   * A staff member's current subject/class teaching and class supervision. This is a read-only view
   * of assignments set in the Academics workspace; it never writes one and confers no authority.
   */
  function assignmentsPanel(): HTMLElement | null {
    const profile = state.assignmentsStaff;
    if (profile === null) {
      return null;
    }
    const children: (Node | string)[] = [];
    if (state.assignmentsLoading) {
      children.push(make("p", "zc-muted", "Loading assignments..."));
    } else {
      if (state.teachingAssignments.length === 0) {
        children.push(make("p", "zc-empty", "No subject teaching assignments are recorded."));
      } else {
        children.push(make("p", "zc-muted", "Subject teaching"));
        const list = make("ul", "zc-list");
        for (const assignment of state.teachingAssignments) {
          list.append(make("li", undefined, teachingAssignmentLabel(assignment)));
        }
        children.push(list);
      }
      if (state.supervisionAssignments.length === 0) {
        children.push(make("p", "zc-empty", "No class supervision is recorded."));
      } else {
        children.push(make("p", "zc-muted", "Class supervision"));
        const list = make("ul", "zc-list");
        for (const assignment of state.supervisionAssignments) {
          list.append(make("li", undefined, supervisionAssignmentLabel(assignment)));
        }
        children.push(list);
      }
    }
    children.push(
      button("Close assignments", "quiet", () => {
        state.assignmentsStaff = null;
        render();
      }),
    );
    return section(
      "Teaching assignments - " + staffLabel(profile),
      children,
      "zc-people-staff-assignments",
    );
  }

  function render(): void {
    const panels: HTMLElement[] = [];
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
    const assignments = assignmentsPanel();
    if (assignments !== null) {
      panels.push(assignments);
    }
    const staffPhoto = staffPhotoPanel();
    if (staffPhoto !== null) {
      panels.push(staffPhoto);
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
      const availability: Record<string, boolean> = {
        students: gates.viewStudents,
        guardians: gates.viewGuardians,
        staff: gates.viewStaff,
      };
      let shown = 0;
      for (const link of tabs.querySelectorAll<HTMLElement>("[data-people-tab]")) {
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
