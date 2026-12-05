// Raspberry Pi Wi-Fi from the app: its own hotspot, a home network, or off
// (docs/plans/20261205_124017_footswitch_shortcuts_and_pi_wifi.md, HUB_WIFI).
// HUB_WIFI is hub-local like HUB_BOOT_LOGO: the hub answers it and never
// forwards it to the Captain. A password only travels in an apply request;
// the hub never sends one back, and nothing here logs or stores it.
import { onFirmwareMessage, sendAndAwait, type FirmwareMessage } from "./protocol";

export const WIFI_MODES = ["hotspot", "client", "off"] as const;
export type WifiMode = typeof WIFI_MODES[number];

export interface WifiStatus {
  supported: boolean;
  /** null when the hub reports a mode this editor does not know. */
  mode: WifiMode | null;
  hotspot: { ssid: string | null; country: string | null };
  client: { ssid: string | null };
  /** Hotspot running, or joined to the home network. */
  connected: boolean;
  /** A Wi-Fi change (from the app or the footswitch shortcut) is running. */
  busy: boolean;
  error: string | null;
}

/** An omitted password keeps the stored one. */
export type WifiApplyRequest =
  | { mode: "hotspot"; ssid: string; password?: string; country: string }
  | { mode: "client"; ssid: string; password?: string }
  | { mode: "off" };

export const WIFI_STATUS_TIMEOUT_MS = 8000;
/** The first reply to an apply ("applying", or a refusal) comes at once. */
export const WIFI_REQUEST_TIMEOUT_MS = 10000;
/** Joining a network waits up to 30 s on the Pi, and a failure then restores
 * the previous Wi-Fi, so the final status can take about a minute. */
export const WIFI_APPLY_TIMEOUT_MS = 90000;

export const SSID_MAX_BYTES = 32;
export const PASSWORD_MIN = 8;
export const PASSWORD_MAX = 63;

export const NO_RESULT_MESSAGE = "The Raspberry Pi did not report the result. If this phone or computer "
  + "used its Wi-Fi, reconnect and check the Wi-Fi status here.";
export const LOST_MESSAGE = "The connection to the Raspberry Pi was lost before it reported the result. "
  + "If this phone or computer used its Wi-Fi, reconnect and check the Wi-Fi status here.";
export const BUSY_MESSAGE = "The Raspberry Pi is already changing its Wi-Fi. Try again in a moment.";

export function isWifiMode(value: unknown): value is WifiMode {
  return typeof value === "string" && (WIFI_MODES as readonly string[]).includes(value);
}

// ---- Validation (the hub and its root helper check all of it again) ----

/** `label` names the field in the message, e.g. "hotspot name". */
export function ssidProblem(ssid: string, label: string): string | null {
  const bytes = new TextEncoder().encode(ssid).length;
  if (bytes === 0) return `Enter the ${label}.`;
  if (bytes > SSID_MAX_BYTES) {
    return `The ${label} is too long: use at most ${SSID_MAX_BYTES} letters (accented letters and symbols count as 2 or more).`;
  }
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(ssid)) return `The ${label} cannot contain control characters.`;
  return null;
}

export function passwordProblem(password: string): string | null {
  if (/[^\x20-\x7e]/.test(password)) {
    return "Use only unaccented letters, digits, spaces and common symbols in the password.";
  }
  if (password.length < PASSWORD_MIN || password.length > PASSWORD_MAX) {
    return `The password must be ${PASSWORD_MIN} to ${PASSWORD_MAX} characters.`;
  }
  return null;
}

export function countryProblem(country: string): string | null {
  return /^[A-Z]{2}$/.test(country) ? null : "Enter the country as two capital letters, for example US or IT.";
}

/** Whether the Pi keeps a password the request may leave out: any configured
 * hotspot (renaming it keeps its password), or the same home network. */
export function hasStoredPassword(status: WifiStatus | null, mode: "hotspot" | "client", ssid: string): boolean {
  if (!status) return false;
  return mode === "hotspot" ? status.hotspot.ssid !== null : status.client.ssid !== null && status.client.ssid === ssid;
}

/** Why the request cannot be sent; empty when it can. With `status`, a
 * missing password is refused unless the Pi has one stored for it. */
export function wifiRequestProblems(request: WifiApplyRequest, status?: WifiStatus | null): string[] {
  if (request.mode === "off") return [];
  const problems: string[] = [];
  const ssid = ssidProblem(request.ssid, request.mode === "hotspot" ? "hotspot name" : "network name");
  if (ssid) problems.push(ssid);
  if (request.password) {
    const password = passwordProblem(request.password);
    if (password) problems.push(password);
  } else if (status !== undefined && !hasStoredPassword(status, request.mode, request.ssid)) {
    problems.push(request.mode === "hotspot" ? "Enter a password for the hotspot." : "Enter the password of this network.");
  }
  if (request.mode === "hotspot") {
    const country = countryProblem(request.country);
    if (country) problems.push(country);
  }
  return problems;
}

// ---- Replies ----

function text(value: unknown): string | null {
  return typeof value === "string" && value !== "" ? value : null;
}

function record(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
}

export function unsupportedWifi(): WifiStatus {
  return { supported: false, mode: null, hotspot: { ssid: null, country: null }, client: { ssid: null },
           connected: false, busy: false, error: null };
}

/** Lenient: a missing or odd field reads as unknown, never as a crash. */
export function parseWifiStatus(reply: Extract<FirmwareMessage, { type: "HUB_WIFI" }>): WifiStatus {
  const hotspot = record(reply.hotspot), client = record(reply.client);
  return {
    supported: reply.supported === true,
    mode: isWifiMode(reply.mode) ? reply.mode : null,
    hotspot: { ssid: text(hotspot.ssid), country: text(hotspot.country) },
    client: { ssid: text(client.ssid) },
    connected: reply.connected === true,
    busy: reply.busy === true,
    error: text(reply.error),
  };
}

function sentence(value: string): string {
  const trimmed = value.trim();
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`;
}

/** A hub ERROR reply in plain words. */
function refusal(error: unknown, detail?: unknown): string {
  const code = typeof error === "string" ? error.trim() : "";
  if (code === "busy" || code === "wifi_busy") return BUSY_MESSAGE;
  if (code === "unknown_type") return "Update the Raspberry Pi software to change its Wi-Fi from the app.";
  if (code === "disconnected") return LOST_MESSAGE;
  const reason = text(detail) ?? code;
  return `The Raspberry Pi refused the change: ${sentence(reason || "unknown error")}`;
}

/** A failed sendAndAwait in plain words; `reply` is the ERROR it got, if any. */
function sendFailure(error: unknown, reply: FirmwareMessage | null): string {
  if (reply?.type === "ERROR") return refusal(reply.error, reply.detail);
  const message = error instanceof Error ? error.message : String(error);
  if (message.startsWith("error:")) return refusal(message.slice("error:".length));
  if (message.startsWith("timeout")) return "The Raspberry Pi did not answer. Check the connection and try again.";
  return `The Raspberry Pi could not be reached: ${sentence(message)}`;
}

// ---- Requests ----

/** An older hub forwards HUB_WIFI to the Captain, which answers ERROR. */
export async function hubWifiStatus(): Promise<WifiStatus> {
  let reply: FirmwareMessage;
  try { reply = await sendAndAwait({ type: "HUB_WIFI", action: "status" }, WIFI_STATUS_TIMEOUT_MS); }
  catch (error) {
    if (error instanceof Error && error.message.startsWith("error:")
        && !error.message.startsWith("error: disconnected")) return unsupportedWifi();
    throw error;
  }
  if (reply.type !== "HUB_WIFI") return unsupportedWifi();
  return parseWifiStatus(reply);
}

function wire(request: WifiApplyRequest): Record<string, unknown> {
  if (request.mode === "off") return { mode: "off" };
  return {
    mode: request.mode,
    ssid: request.ssid,
    ...(request.password ? { password: request.password } : {}),
    ...(request.mode === "hotspot" ? { country: request.country } : {}),
  };
}

/** Settles with `promise`, or rejects on the deadline or when `signal` aborts. */
function settle<T>(promise: Promise<T>, timeoutMs: number, signal?: AbortSignal): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const done = () => { clearTimeout(timer); signal?.removeEventListener("abort", aborted); };
    const aborted = () => { done(); reject(new Error(LOST_MESSAGE)); };
    const timer = setTimeout(() => { done(); reject(new Error(NO_RESULT_MESSAGE)); }, timeoutMs);
    if (signal?.aborted) { aborted(); return; }
    signal?.addEventListener("abort", aborted, { once: true });
    promise.then(value => { done(); resolve(value); }, error => { done(); reject(error); });
  });
}

export interface ApplyOptions {
  /** The hub accepted the request and started the change. */
  onApplying?: () => void;
  /** Abort the wait for the final status (the connection is gone). */
  signal?: AbortSignal;
  timeoutMs?: number;
}

let applySequence = 0;

/** Apply a Wi-Fi setup. Resolves with the final status, whose `error` is set
 * when the Pi could not apply it (it then restores its previous Wi-Fi);
 * rejects with a readable message when the hub refuses or goes silent. */
export async function applyHubWifi(request: WifiApplyRequest, options: ApplyOptions = {}): Promise<WifiStatus> {
  const problems = wifiRequestProblems(request);
  if (problems.length > 0) throw new Error(problems[0]);
  const { onApplying, signal, timeoutMs = WIFI_APPLY_TIMEOUT_MS } = options;
  if (signal?.aborted) throw new Error(LOST_MESSAGE);

  // The final status shares the request id but arrives after sendAndAwait
  // has settled on "applying", so it is caught here, subscribed first.
  const id = `wifi-${Date.now().toString(36)}-${++applySequence}`;
  let reply: FirmwareMessage | null = null;
  let finish!: (message: FirmwareMessage) => void;
  const final = new Promise<FirmwareMessage>(resolve => { finish = resolve; });
  const unlisten = await onFirmwareMessage(message => {
    if ((message as { id?: unknown }).id !== id) return;
    if (message.type === "HUB_WIFI" && message.phase === "applying") return;
    reply = message;
    finish(message);
  });
  try {
    let first: FirmwareMessage;
    try {
      first = await sendAndAwait({ type: "HUB_WIFI", id, action: "apply", ...wire(request) }, WIFI_REQUEST_TIMEOUT_MS);
    } catch (error) {
      throw new Error(sendFailure(error, reply));
    }
    if (first.type !== "HUB_WIFI") throw new Error("The Raspberry Pi returned an unexpected Wi-Fi response.");
    if (first.phase !== "applying") {
      // Answered at once: a refusal, or nothing to change. Busy means
      // another change (e.g. the footswitch shortcut) is still running.
      const status = parseWifiStatus(first);
      if (status.busy || status.error === "busy" || status.error === "wifi_busy") throw new Error(BUSY_MESSAGE);
      return status;
    }
    onApplying?.();
    const last = await settle(final, timeoutMs, signal);
    if (last.type === "ERROR") throw new Error(refusal(last.error, last.detail));
    if (last.type !== "HUB_WIFI") throw new Error("The Raspberry Pi returned an unexpected Wi-Fi response.");
    return parseWifiStatus(last);
  } finally {
    unlisten();
  }
}
