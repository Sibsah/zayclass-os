// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The student ID-card workspace: one student's portrait, authoritative identity and card lifecycle.
 *
 * The server renders the frame; this module fills it from the student-identity API and wires the
 * interactions. It holds no authorization logic: every gate below is a convenience that hides a
 * control, and the API re-checks the permission, the student object and the tenant on every call. It
 * writes with ``textContent`` only, never persists a credential, and never reads client storage. The
 * portrait and QR are fetched as same-origin images carrying the session cookie, so the bytes still
 * leave the server only through an authorized read.
 */

import type { BootstrapConfig } from "./bootstrap.js";
import { clearAlert, setAlert } from "./dom.js";
import { mutationFailureMessage } from "./errors.js";
import { apiFetch } from "./http.js";
import { createSensitiveClient } from "./step-up.js";

interface PlacementData {
  class_name: string;
  arm_name: string;
  session_name: string;
}

interface CardData {
  id: string;
  public_id: string;
  status: string;
  issued_at: string;
  revoked_at: string | null;
}

interface IdCardData {
  student_id: string;
  full_name: string;
  admission_number: string;
  admission_year: number | null;
  has_photo: boolean;
  placement: PlacementData | null;
  card: CardData | null;
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" ? (value as Record<string, unknown>) : null;
}

function readPlacement(value: unknown): PlacementData | null {
  const record = asRecord(value);
  if (record === null) {
    return null;
  }
  const className = typeof record.class_name === "string" ? record.class_name : "";
  if (className === "") {
    return null;
  }
  return {
    class_name: className,
    arm_name: typeof record.arm_name === "string" ? record.arm_name : "",
    session_name: typeof record.session_name === "string" ? record.session_name : "",
  };
}

function readCard(value: unknown): CardData | null {
  const record = asRecord(value);
  if (record === null || typeof record.public_id !== "string") {
    return null;
  }
  return {
    id: typeof record.id === "string" ? record.id : "",
    public_id: record.public_id,
    status: typeof record.status === "string" ? record.status : "",
    issued_at: typeof record.issued_at === "string" ? record.issued_at : "",
    revoked_at: typeof record.revoked_at === "string" ? record.revoked_at : null,
  };
}

function readIdCard(data: unknown): IdCardData | null {
  const record = asRecord(data);
  if (record === null || typeof record.student_id !== "string") {
    return null;
  }
  return {
    student_id: record.student_id,
    full_name: typeof record.full_name === "string" ? record.full_name : "",
    admission_number: typeof record.admission_number === "string" ? record.admission_number : "",
    admission_year: typeof record.admission_year === "number" ? record.admission_year : null,
    has_photo: record.has_photo === true,
    placement: readPlacement(record.placement),
    card: readCard(record.card),
  };
}

export function initStudentCard(config: BootstrapConfig): void {
  const host = document.querySelector<HTMLElement>("[data-student-card-host]");
  if (host === null || typeof config.studentIdentityUrl !== "string") {
    return;
  }
  const base = config.studentIdentityUrl.replace(/\/+$/, "");
  const studentId = new URLSearchParams(window.location.search).get("student") ?? "";
  const sensitive = createSensitiveClient(config);

  const alertBox = host.querySelector<HTMLElement>("#zc-card-alert");
  const loading = host.querySelector<HTMLElement>("[data-card-loading]");
  const missing = host.querySelector<HTMLElement>("[data-card-missing]");
  const body = host.querySelector<HTMLElement>("[data-card-body]");
  const controls = host.querySelector<HTMLElement>("[data-card-controls]");
  const photoForm = host.querySelector<HTMLFormElement>("[data-card-photo-form]");
  const photoInput = host.querySelector<HTMLInputElement>("[data-card-photo-input]");
  const issueButton = host.querySelector<HTMLButtonElement>("[data-card-issue]");
  const reissueButton = host.querySelector<HTMLButtonElement>("[data-card-reissue]");
  const revokeButton = host.querySelector<HTMLButtonElement>("[data-card-revoke]");
  const printButton = host.querySelector<HTMLButtonElement>("[data-card-print]");
  const photo = host.querySelector<HTMLImageElement>("[data-card-photo]");
  const photoEmpty = host.querySelector<HTMLElement>("[data-card-photo-empty]");
  const qr = host.querySelector<HTMLImageElement>("[data-card-qr]");
  const qrEmpty = host.querySelector<HTMLElement>("[data-card-qr-empty]");
  const publicId = host.querySelector<HTMLElement>("[data-card-public-id]");
  const name = host.querySelector<HTMLElement>("[data-card-name]");
  const admission = host.querySelector<HTMLElement>("[data-card-admission]");
  const placement = host.querySelector<HTMLElement>("[data-card-placement]");
  const session = host.querySelector<HTMLElement>("[data-card-session]");
  const status = host.querySelector<HTMLElement>("[data-card-status]");

  if (studentId === "") {
    if (loading !== null) {
      loading.hidden = true;
    }
    if (missing !== null) {
      missing.hidden = false;
    }
    return;
  }

  let current: IdCardData | null = null;

  function busy(button: HTMLButtonElement | null, on: boolean, label?: string): void {
    if (button === null) {
      return;
    }
    button.disabled = on;
    if (label !== undefined) {
      button.textContent = on ? "Working…" : label;
    }
  }

  async function reload(): Promise<void> {
    const result = await apiFetch(base + "/students/" + encodeURIComponent(studentId) + "/card");
    if (!result.ok) {
      if (loading !== null) {
        loading.hidden = true;
      }
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "Could not load this student's card."),
      );
      return;
    }
    current = readIdCard(result.data);
    if (loading !== null) {
      loading.hidden = true;
    }
    if (current === null) {
      if (missing !== null) {
        missing.hidden = false;
      }
      return;
    }
    render();
  }

  function render(): void {
    if (current === null || body === null) {
      return;
    }
    const view = current;
    const nonce = String(Date.now());
    if (name !== null) {
      name.textContent = view.full_name === "" ? "—" : view.full_name;
    }
    if (admission !== null) {
      admission.textContent = view.admission_number === "" ? "—" : view.admission_number;
    }
    if (placement !== null) {
      const parts = [view.placement?.class_name ?? "", view.placement?.arm_name ?? ""].filter(
        (part) => part !== "",
      );
      placement.textContent = parts.length === 0 ? "Not currently placed" : parts.join(" · ");
    }
    if (session !== null) {
      session.textContent = view.placement?.session_name || "—";
    }
    if (status !== null) {
      status.textContent = view.card === null ? "No active card" : view.card.status;
    }
    if (photo !== null) {
      photo.hidden = !view.has_photo;
      if (view.has_photo) {
        photo.src =
          base + "/students/" + encodeURIComponent(view.student_id) + "/photo?v=" + nonce;
      } else {
        photo.removeAttribute("src");
      }
    }
    if (photoEmpty !== null) {
      photoEmpty.hidden = view.has_photo;
    }
    const hasCard = view.card !== null;
    if (qr !== null) {
      qr.hidden = !hasCard;
      if (hasCard) {
        qr.src = base + "/students/" + encodeURIComponent(view.student_id) + "/card/qr.svg?v=" + nonce;
      } else {
        qr.removeAttribute("src");
      }
    }
    if (qrEmpty !== null) {
      qrEmpty.hidden = hasCard;
    }
    if (publicId !== null) {
      publicId.hidden = !hasCard;
      publicId.textContent = view.card?.public_id ?? "";
    }
    body.hidden = false;
    if (controls !== null) {
      controls.hidden = false;
    }
    if (issueButton !== null) {
      issueButton.hidden = hasCard;
    }
    const active = view.card !== null && view.card.status === "active";
    if (reissueButton !== null) {
      reissueButton.hidden = !hasCard;
    }
    if (revokeButton !== null) {
      revokeButton.hidden = !active;
    }
    if (printButton !== null) {
      printButton.hidden = !hasCard;
    }
    if (photoForm !== null) {
      photoForm.hidden = false;
    }
  }

  async function mutate(
    path: string,
    options: { method: string; body?: unknown; button?: HTMLButtonElement | null; label?: string },
  ): Promise<void> {
    clearAlert(alertBox);
    busy(options.button ?? null, true, options.label);
    try {
      const result = await sensitive.sensitiveFetch(base + "/students/" + encodeURIComponent(studentId) + path, {
        method: options.method,
        body: options.body,
      });
      if (!result.ok) {
        setAlert(
          alertBox,
          mutationFailureMessage(result.status, result.data, "That action could not be completed."),
        );
        return;
      }
      await reload();
    } finally {
      busy(options.button ?? null, false, options.label);
    }
  }

  issueButton?.addEventListener("click", () => {
    void mutate("/card", { method: "POST", button: issueButton, label: "Issue card" });
  });

  reissueButton?.addEventListener("click", () => {
    const reason = window.prompt("Why is this card being reissued?");
    if (reason === null || reason.trim() === "") {
      return;
    }
    void mutate("/card/reissue", {
      method: "POST",
      body: { reason: reason.trim() },
      button: reissueButton,
      label: "Reissue card",
    });
  });

  revokeButton?.addEventListener("click", () => {
    const reason = window.prompt("Why is this card being revoked?");
    if (reason === null || reason.trim() === "") {
      return;
    }
    void mutate("/card/revoke", {
      method: "POST",
      body: { reason: reason.trim() },
      button: revokeButton,
      label: "Revoke card",
    });
  });

  printButton?.addEventListener("click", () => {
    window.print();
  });

  photoForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    const file = photoInput?.files?.[0];
    if (file === undefined) {
      setAlert(alertBox, "Choose an image first.");
      return;
    }
    const data = new FormData();
    data.append("file", file);
    clearAlert(alertBox);
    void (async () => {
      const result = await sensitive.sensitiveFetch(base + "/students/" + encodeURIComponent(studentId) + "/photo", {
        method: "POST",
        formData: data,
      });
      if (!result.ok) {
        setAlert(
          alertBox,
          mutationFailureMessage(result.status, result.data, "That portrait was not accepted."),
        );
        return;
      }
      if (photoInput !== null) {
        photoInput.value = "";
      }
      await reload();
    })();
  });

  void reload();
}
