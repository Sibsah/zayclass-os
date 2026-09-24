// @generated. Edit frontend/src/*.ts, not this compiled file under web/static/web/js.

/**
 * The daily student attendance workspace: a card scanner and the day's register.
 *
 * The server renders the frame; this module fills it from the attendance API and wires the camera and
 * the register controls. It holds no authorization logic: a control it hides is a convenience, and the
 * API re-checks the caller's mark, edit, close or summary authority against the bound school on every
 * call. Possession of a QR code identifies a card and grants nothing - the scan is an ordinary
 * authorized write. No timestamp is ever sent: the recorded instant is the server's, and the client
 * only ever names an academic date to look at. Nothing here is persisted; the session lives in its
 * HttpOnly cookie and the CSRF proof in memory.
 */

import type { BootstrapConfig } from "./bootstrap.js";
import {
  type AttendanceState,
  type RegisterRow,
  type ScanConfirmation,
  isRepeatScan,
  placementLabel,
  readCloseResult,
  readCorrection,
  readRegisterPage,
  readScanConfirmation,
  readStates,
} from "./attendance-model.js";
import { clearChildren, clearAlert, setAlert } from "./dom.js";
import { mutationFailureMessage } from "./errors.js";
import { apiFetch } from "./http.js";
import { createSensitiveClient } from "./step-up.js";

interface DetectedBarcode {
  rawValue: string;
}

interface BarcodeDetectorLike {
  detect(source: CanvasImageSource): Promise<DetectedBarcode[]>;
}

type BarcodeDetectorConstructor = new (options?: { formats?: string[] }) => BarcodeDetectorLike;

interface MediaStreamLike {
  getTracks(): MediaStreamTrack[];
}

const PAGE_SIZE = 50;
const SCAN_INTERVAL_MS = 400;

function detectorConstructor(): BarcodeDetectorConstructor | undefined {
  return (window as unknown as { BarcodeDetector?: BarcodeDetectorConstructor }).BarcodeDetector;
}

export function initAttendance(config: BootstrapConfig): void {
  const host = document.querySelector<HTMLElement>("[data-attendance-host]");
  if (host === null || typeof config.attendanceUrl !== "string") {
    return;
  }
  const base = config.attendanceUrl.replace(/\/+$/, "");
  const sensitive = createSensitiveClient(config);

  const alertBox = host.querySelector<HTMLElement>("#zc-attendance-alert");
  let pageOffset = 0;
  let pageTotal = 0;
  let pageIsClosed = false;
  let listStates: AttendanceState[] = [];

  const dateInput = host.querySelector<HTMLInputElement>("[data-reg-date]");
  const refreshButton = host.querySelector<HTMLButtonElement>("[data-reg-refresh]");
  const statusBadge = host.querySelector<HTMLElement>("[data-reg-status]");
  const summaryBox = host.querySelector<HTMLElement>("[data-reg-summary]");
  const loading = host.querySelector<HTMLElement>("[data-reg-loading]");
  const empty = host.querySelector<HTMLElement>("[data-reg-empty]");
  const rowsBody = host.querySelector<HTMLElement>("[data-reg-rows]");
  const prevButton = host.querySelector<HTMLButtonElement>("[data-reg-prev]");
  const nextButton = host.querySelector<HTMLButtonElement>("[data-reg-next]");
  const pageNote = host.querySelector<HTMLElement>("[data-reg-page-note]");
  const closeReason = host.querySelector<HTMLInputElement>("[data-reg-close-reason]");
  const closeButton = host.querySelector<HTMLButtonElement>("[data-reg-close]");

  const video = host.querySelector<HTMLVideoElement>("[data-scan-video]");
  const startButton = host.querySelector<HTMLButtonElement>("[data-scan-start]");
  const stopButton = host.querySelector<HTMLButtonElement>("[data-scan-stop]");
  const scanNote = host.querySelector<HTMLElement>("[data-scan-note]");
  const manualInput = host.querySelector<HTMLInputElement>("[data-scan-code]");
  const manualButton = host.querySelector<HTMLButtonElement>("[data-scan-submit]");
  const resultBox = host.querySelector<HTMLElement>("[data-scan-result]");

  let stream: MediaStreamLike | null = null;
  let detector: BarcodeDetectorLike | null = null;
  let timer = 0;
  let detecting = false;
  let lastCode: string | null = null;
  let lastAt = 0;

  function setNote(text: string): void {
    if (scanNote !== null) {
      scanNote.textContent = text;
      scanNote.hidden = text === "";
    }
  }

  function stopCamera(): void {
    if (timer !== 0) {
      window.clearInterval(timer);
      timer = 0;
    }
    if (stream !== null) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      stream = null;
    }
    detector = null;
    if (video !== null) {
      video.srcObject = null;
      video.hidden = true;
    }
    if (startButton !== null) {
      startButton.hidden = false;
    }
    if (stopButton !== null) {
      stopButton.hidden = true;
    }
    setNote("");
  }

  async function tick(): Promise<void> {
    if (detector === null || video === null || video.readyState < 2 || detecting) {
      return;
    }
    detecting = true;
    try {
      const found = await detector.detect(video);
      const first = found[0];
      if (first !== undefined) {
        const value = first.rawValue;
        if (!isRepeatScan(lastCode, lastAt, value, Date.now())) {
          lastCode = value;
          lastAt = Date.now();
          await submitScan(value);
        }
      }
    } catch {
      // A frame the detector cannot read is ordinary: the next tick tries again.
    } finally {
      detecting = false;
    }
  }

  async function startCamera(): Promise<void> {
    const Detector = detectorConstructor();
    clearAlert(alertBox);
    if (Detector === undefined || navigator.mediaDevices === undefined || video === null) {
      setNote("This browser cannot open the camera. Enter the code from the card below.");
      return;
    }
    try {
      stream = (await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "environment" },
      })) as unknown as MediaStreamLike;
    } catch {
      setNote("The camera could not be opened. Check the permission and try again.");
      return;
    }
    video.srcObject = stream as unknown as MediaStream;
    video.hidden = false;
    setNote("Point the camera at a student card's code.");
    try {
      await video.play();
    } catch {
      setNote("The camera started but no picture arrived. Try again.");
    }
    detector = new Detector({ formats: ["qr_code"] });
    if (startButton !== null) {
      startButton.hidden = true;
    }
    if (stopButton !== null) {
      stopButton.hidden = false;
    }
    timer = window.setInterval(() => {
      void tick();
    }, SCAN_INTERVAL_MS);
  }

  function renderResult(confirmation: ScanConfirmation): void {
    if (resultBox === null) {
      return;
    }
    clearChildren(resultBox);
    const heading = document.createElement("strong");
    heading.textContent = confirmation.full_name;
    const placement = placementLabel(confirmation.class_name, confirmation.arm_name);
    const line = document.createElement("p");
    line.className = "zc-muted";
    line.textContent = [placement, confirmation.state_label].filter((part) => part !== "").join(" · ");
    const note = document.createElement("p");
    note.className = "zc-muted";
    note.textContent = confirmation.already_marked
      ? "This student was already marked today."
      : confirmation.message || "Attendance recorded.";
    resultBox.append(heading, line, note);
    resultBox.hidden = false;
  }

  async function submitScan(code: string): Promise<void> {
    const value = code.trim();
    if (value === "") {
      return;
    }
    clearAlert(alertBox);
    const result = await apiFetch(base + "/scan", {
      method: "POST",
      body: { card_public_id: value },
    });
    if (!result.ok) {
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That card could not be marked."),
      );
      return;
    }
    const confirmation = readScanConfirmation(result.data);
    if (confirmation === null) {
      setAlert(alertBox, "The scan returned an unexpected response.");
      return;
    }
    renderResult(confirmation);
    await loadRegister();
  }

  function option(label: string, value: string): HTMLOptionElement {
    const item = document.createElement("option");
    item.value = value;
    item.textContent = label;
    return item;
  }

  function stateOptions(): HTMLSelectElement {
    const select = document.createElement("select");
    select.className = "zc-attendance__state";
    for (const state of listStates) {
      select.appendChild(option(state.label, state.code));
    }
    return select;
  }

  async function markRow(studentId: string, stateCode: string): Promise<void> {
    clearAlert(alertBox);
    const result = await apiFetch(base + "/mark", {
      method: "POST",
      body: { student_id: studentId, state_code: stateCode },
    });
    if (!result.ok) {
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That student could not be marked."),
      );
      return;
    }
    await loadRegister();
  }

  async function correctRow(recordId: string, stateCode: string): Promise<void> {
    const reason = window.prompt("Why is this attendance being corrected?");
    if (reason === null || reason.trim() === "") {
      return;
    }
    clearAlert(alertBox);
    const result = await sensitive.sensitiveFetch(
      base + "/records/" + encodeURIComponent(recordId) + "/correct",
      { method: "POST", body: { state_code: stateCode, reason: reason.trim() } },
    );
    if (!result.ok) {
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "That correction was not saved."),
      );
      return;
    }
    if (readCorrection(result.data) === null) {
      setAlert(alertBox, "The correction returned an unexpected response.");
      return;
    }
    await loadRegister();
  }

  function renderRow(row: RegisterRow): HTMLTableRowElement {
    const tr = document.createElement("tr");
    const name = tr.insertCell();
    name.textContent = row.full_name || "—";
    const admission = tr.insertCell();
    admission.textContent = row.admission_number || "—";
    const placement = tr.insertCell();
    placement.textContent = placementLabel(row.class_name, row.arm_name) || "—";
    const state = tr.insertCell();
    if (row.restricted) {
      state.textContent = "Restricted";
    } else {
      state.textContent = row.state_code === "" ? "Unmarked" : row.state_label || row.state_code;
    }
    const actions = tr.insertCell();

    if (row.restricted) {
      // The server refuses ordinary marking for this student. Show the safe indicator and no
      // control, so the register neither hides the student nor offers an action that will be denied.
      actions.textContent = "Unavailable";
      return tr;
    }
    if (pageIsClosed) {
      return tr;
    }
    const select = stateOptions();
    if (row.state_code !== "") {
      select.value = row.state_code;
    }
    actions.appendChild(select);
    if (row.record_id === null) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "zc-button zc-button--quiet";
      button.textContent = "Mark";
      button.addEventListener("click", () => {
        button.disabled = true;
        void markRow(row.student_id, select.value).finally(() => {
          button.disabled = false;
        });
      });
      actions.appendChild(button);
    } else {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "zc-button zc-button--quiet";
      button.textContent = "Correct";
      button.addEventListener("click", () => {
        void correctRow(row.record_id as string, select.value);
      });
      actions.appendChild(button);
    }
    return tr;
  }

  function renderSummary(record: NonNullable<ReturnType<typeof readRegisterPage>>): void {
    if (statusBadge !== null) {
      const statusLabel =
        record.status === "closed"
          ? "Closed"
          : record.status === "not_started"
            ? "Not started"
            : "Open";
      statusBadge.textContent = statusLabel;
      statusBadge.className =
        "zc-badge " + (record.status === "open" ? "zc-badge--plane" : "");
    }
    if (summaryBox === null || record.summary === null) {
      return;
    }
    clearChildren(summaryBox);
    const summary = record.summary;
    const lines = [
      ["Expected", summary.expected],
      ["Marked", summary.marked],
      ["Unmarked", summary.unmarked],
    ] as const;
    for (const [label, value] of lines) {
      const chip = document.createElement("span");
      chip.className = "zc-attendance__count";
      chip.textContent = label + ": " + String(value);
      summaryBox.appendChild(chip);
    }
    for (const count of summary.counts) {
      const chip = document.createElement("span");
      chip.className = "zc-attendance__count";
      chip.textContent = count.label + ": " + String(count.value);
      summaryBox.appendChild(chip);
    }
  }

  function renderRegister(record: NonNullable<ReturnType<typeof readRegisterPage>>): void {
    pageIsClosed = record.status === "closed";
    if (dateInput !== null && dateInput.value === "") {
      dateInput.value = record.academic_date;
    }
    pageTotal = record.total;
    renderSummary(record);
    if (rowsBody !== null) {
      clearChildren(rowsBody);
      for (const row of record.rows) {
        rowsBody.appendChild(renderRow(row));
      }
    }
    if (empty !== null) {
      empty.hidden = record.rows.length > 0;
    }
    if (pageNote !== null) {
      const from = record.total === 0 ? 0 : record.offset + 1;
      const to = record.offset + record.rows.length;
      pageNote.textContent = "Showing " + String(from) + "–" + String(to) + " of " + String(record.total);
    }
    if (prevButton !== null) {
      prevButton.disabled = record.offset <= 0;
    }
    if (nextButton !== null) {
      nextButton.disabled = record.offset + record.limit >= record.total;
    }
    if (closeButton !== null) {
      closeButton.disabled = pageIsClosed;
    }
  }

  async function loadRegister(): Promise<void> {
    if (loading !== null) {
      loading.hidden = false;
    }
    const params = new URLSearchParams();
    if (dateInput !== null && dateInput.value !== "") {
      params.set("academic_date", dateInput.value);
    }
    params.set("offset", String(pageOffset));
    params.set("limit", String(PAGE_SIZE));
    const result = await apiFetch(base + "/register?" + params.toString());
    if (loading !== null) {
      loading.hidden = true;
    }
    if (!result.ok) {
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "The register could not be loaded."),
      );
      return;
    }
    const record = readRegisterPage(result.data);
    if (record === null) {
      setAlert(alertBox, "The register returned an unexpected response.");
      return;
    }
    renderRegister(record);
  }

  async function loadStates(): Promise<void> {
    const result = await apiFetch(base + "/states");
    if (!result.ok) {
      return;
    }
    listStates = readStates(result.data);
  }

  async function closeRegister(): Promise<void> {
    const reason = closeReason === null ? "" : closeReason.value.trim();
    if (reason === "") {
      setAlert(alertBox, "Give a reason before closing the register.");
      return;
    }
    clearAlert(alertBox);
    const body: Record<string, unknown> = { reason };
    if (dateInput !== null && dateInput.value !== "") {
      body.academic_date = dateInput.value;
    }
    const result = await sensitive.sensitiveFetch(base + "/register/close", {
      method: "POST",
      body,
    });
    if (!result.ok) {
      setAlert(
        alertBox,
        mutationFailureMessage(result.status, result.data, "The register could not be closed."),
      );
      return;
    }
    const closed = readCloseResult(result.data);
    if (closed === null) {
      setAlert(alertBox, "Closing the register returned an unexpected response.");
      return;
    }
    setAlert(
      alertBox,
      closed.absent_recorded === 0
        ? "Register closed."
        : "Register closed; " + String(closed.absent_recorded) + " student(s) recorded absent.",
      "info",
    );
    await loadRegister();
  }

  startButton?.addEventListener("click", () => {
    void startCamera();
  });
  stopButton?.addEventListener("click", () => {
    stopCamera();
  });
  manualButton?.addEventListener("click", () => {
    if (manualInput !== null) {
      void submitScan(manualInput.value);
    }
  });
  manualInput?.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      void submitScan(manualInput.value);
    }
  });
  refreshButton?.addEventListener("click", () => {
    pageOffset = 0;
    void loadRegister();
  });
  dateInput?.addEventListener("change", () => {
    pageOffset = 0;
    void loadRegister();
  });
  prevButton?.addEventListener("click", () => {
    pageOffset = Math.max(0, pageOffset - PAGE_SIZE);
    void loadRegister();
  });
  nextButton?.addEventListener("click", () => {
    if (pageOffset + PAGE_SIZE < pageTotal) {
      pageOffset += PAGE_SIZE;
      void loadRegister();
    }
  });
  closeButton?.addEventListener("click", () => {
    void closeRegister();
  });
  window.addEventListener("pagehide", stopCamera);

  void (async () => {
    await loadStates();
    await loadRegister();
  })();
}
