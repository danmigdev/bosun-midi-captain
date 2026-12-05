import { collectPatchCatalog } from './patch-catalog';
import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";
import { MAX_BANKS } from "./bank-layout";


// --------------------- domain types ---------------------

export type BindingMode =
  | "tap"
  | "latched"
  | "momentary"
  | "long_press_alt"
  | "double_tap";

/** A MIDI message is opaque to the editor core - type + arbitrary params.
 * Concrete shape is described by the firmware's MANIFEST (core + plugins). */
export interface MidiMessage {
  type: string;
  [key: string]: unknown;
}

export interface Action {
  messages: MidiMessage[];
}

export interface Binding {
  switch: string;
  mode: BindingMode;
  label?: string;
  led?: { on?: string; off?: string };
  auto_momentary?: boolean;
  /** Text shown on the TFT (via the hold_effect field) while this latched +
   *  auto-momentary switch is held past the threshold. Empty/absent = nothing. */
  hold_text?: string;
  actions: Record<string, Action>;
}

export interface Patch {
  name?: string;
  tft_color?: string;
  on_enter?: Action;
  /** Optional message chain fired when leaving this patch (symmetric to
   * on_enter). Fires just before the next patch's on_enter. */
  on_exit?: Action;
  bindings: Binding[];
  /** Explicit links: when the user runs "Apply to linked", this patch's
   * full payload (everything except `linked_to`) is copied to each
   * (bank, slot) in this list. The implicit "same-slot-across-banks"
   * links are derived at the UI layer and merged with this list. */
  linked_to?: Array<{ bank: number; slot: number }>;
}


// --------------------- manifest schema (data-driven UI) ---------------------

export type ParamType = "int" | "string" | "enum" | "bool";

export interface ParamSchema {
  type: ParamType;
  label?: string;
  default?: unknown;
  min?: number;
  max?: number;
  pattern?: string;
  values?: Array<string | number>;
  /** Conditional visibility: shown only when all sibling-param values match. */
  if?: Record<string, unknown>;
}

export interface MessageSchema {
  label: string;
  params: Record<string, ParamSchema>;
  summary?: string;          // "Scene {scene}" - template for compact display
  /** Required values in the active plugin's configuration block. */
  requires?: Record<string, unknown>;
}

export interface PluginConfigFieldSchema {
  type: "bool" | "int" | "string" | "enum";
  label?: string;
  default?: boolean | number | string;
  min?: number;
  max?: number;
  values?: Array<string | number>;
}

export interface PluginConfigSchema {
  /** Section key under device.json (e.g. "kemper" → device.kemper). */
  key: string;
  /** Header text shown in Settings. */
  label: string;
  /** Optional hint paragraph rendered above the fields. */
  hint?: string;
  fields: Record<string, PluginConfigFieldSchema>;
}

export interface TftFieldSchema {
  label?: string;
  sample?: string | number;
}

export interface PluginManifestEntry {
  label: string;
  version: string;
  messages: Record<string, MessageSchema>;
  config_schema?: PluginConfigSchema | null;
  tft_fields?: Record<string, TftFieldSchema>;
  default_layout?: Array<Record<string, unknown>>;
}

export interface Manifest {
  core_messages: Record<string, MessageSchema>;
  plugins: Record<string, PluginManifestEntry>;
}

/** One expression-pedal jack config, persisted under device.expression[]. The
 * `message` is a template; the firmware substitutes the live 0..127 position
 * into its `value` field before sending. */
export interface ExpressionConfig {
  jack: number;
  enabled: boolean;
  invert: boolean;
  calibration: { min: number; max: number };
  curve: string;
  message: MidiMessage;
}

/** The core message types the firmware always handles, regardless of which
 * plugins are loaded. Mirrors firmware/schemas/core.json.
 * Used as a fallback so the editor stays usable (Patches/Editor with core MIDI
 * only) when GET_MANIFEST never lands - e.g. a busy link dropping the large
 * plugin manifest response. Keep in sync with the firmware file. */
export const CORE_MESSAGE_TYPES: Record<string, MessageSchema> = {
  cc: {
    label: "Control Change",
    params: {
      channel: { type: "int", min: 1, max: 16, default: 1, label: "Channel" },
      cc:      { type: "int", min: 0, max: 127, default: 0, label: "CC #" },
      value:   { type: "int", min: 0, max: 127, default: 0, label: "Value" },
    },
    summary: "CC {cc}={value} ch {channel}",
  },
  pc: {
    label: "Program Change",
    params: {
      channel: { type: "int", min: 1, max: 16, default: 1, label: "Channel" },
      program: { type: "int", min: 0, max: 127, default: 0, label: "Program" },
    },
    summary: "PC {program} ch {channel}",
  },
  note_on: {
    label: "Note On",
    params: {
      channel:  { type: "int", min: 1, max: 16, default: 1, label: "Channel" },
      note:     { type: "int", min: 0, max: 127, default: 60, label: "Note" },
      velocity: { type: "int", min: 0, max: 127, default: 100, label: "Velocity" },
    },
    summary: "Note On {note} v{velocity} ch {channel}",
  },
  note_off: {
    label: "Note Off",
    params: {
      channel:  { type: "int", min: 1, max: 16, default: 1, label: "Channel" },
      note:     { type: "int", min: 0, max: 127, default: 60, label: "Note" },
      velocity: { type: "int", min: 0, max: 127, default: 64, label: "Velocity" },
    },
    summary: "Note Off {note} ch {channel}",
  },
  delay: {
    label: "Delay",
    params: {
      ms: { type: "int", min: 0, max: 5000, default: 100, label: "Milliseconds" },
    },
    summary: "Wait {ms}ms",
  },
  captain_patch: {
    label: "Switch Captain Patch",
    params: {
      bank: { type: "int", min: 1, max: MAX_BANKS, default: 1, label: "Bank" },
      slot: { type: "int", min: 1, max: 10, default: 1, label: "Slot" },
    },
    summary: "→ Captain {bank}/{slot}",
  },
  captain_bank_step: {
    label: "Step Captain Bank",
    params: {
      delta: { type: "int", min: -10, max: 10, default: 1, label: "Delta (banks)" },
    },
    summary: "Bank step {delta}",
  },
  captain_preview_step: {
    label: "Preview Step",
    params: {
      delta: { type: "int", min: -10, max: 10, default: 1, label: "Delta" },
      scope: { type: "enum", values: ["patch", "bank"], default: "patch", label: "Scope" },
    },
    summary: "Preview {scope} {delta}",
  },
  captain_preview_commit: {
    label: "Preview Commit",
    params: {},
    summary: "Preview commit",
  },
  captain_preview_cancel: {
    label: "Preview Cancel",
    params: {},
    summary: "Preview cancel",
  },
  captain_setlist_step: {
    label: "Setlist Step",
    params: {
      delta: { type: "int", min: -10, max: 10, default: 1, label: "Delta" },
    },
    summary: "Setlist step {delta}",
  },
};

/** Build a minimal manifest from the known core message types, with no
 * plugins. Used when the firmware's GET_MANIFEST never returns so the editor
 * stays usable with core MIDI messages only. */
export function fallbackManifest(): Manifest {
  // Deep-clone so callers can't mutate the shared CORE_MESSAGE_TYPES constant.
  return {
    core_messages: structuredClone(CORE_MESSAGE_TYPES),
    plugins: {},
  };
}

export interface FlattenedSchema extends MessageSchema {
  /** message type id (e.g. "cc" or "kemper_rig") */
  type: string;
  /** display source: "core" or the plugin's label */
  source: string;
}

export function flattenManifest(m: Manifest): FlattenedSchema[] {
  const out: FlattenedSchema[] = [];
  for (const [type, schema] of Object.entries(m.core_messages)) {
    out.push({ ...schema, type, source: "core" });
  }
  for (const plugin of Object.values(m.plugins)) {
    for (const [type, schema] of Object.entries(plugin.messages)) {
      out.push({ ...schema, type, source: plugin.label });
    }
  }
  return out;
}

/** Continuous-control message types usable as an expression-pedal target: any
 * message (core "cc" or a plugin message) whose params include a `value` int
 * field spanning 0..127 - the range the firmware substitutes the live pedal
 * position into. Returns `{ type, label }` entries for a dropdown. Always
 * includes "cc" first (it is a core message and always present). */
export function continuousControlTypes(m: Manifest | null): Array<{ type: string; label: string }> {
  const out: Array<{ type: string; label: string }> = [];
  const seen = new Set<string>();
  const consider = (type: string, schema: MessageSchema, source: string) => {
    if (seen.has(type)) return;
    const v = schema.params?.value;
    if (v && v.type === "int" && (v.min ?? 0) <= 0 && (v.max ?? 0) >= 127) {
      seen.add(type);
      out.push({ type, label: source === "core" ? schema.label : `${source} · ${schema.label}` });
    }
  };
  if (m) {
    for (const [type, schema] of Object.entries(m.core_messages)) consider(type, schema, "core");
    for (const plugin of Object.values(m.plugins)) {
      for (const [type, schema] of Object.entries(plugin.messages)) consider(type, schema, plugin.label);
    }
  }
  // Guarantee "cc" is present and first even if the manifest is missing.
  if (!seen.has("cc")) out.unshift({ type: "cc", label: "Control Change" });
  else {
    const idx = out.findIndex(o => o.type === "cc");
    if (idx > 0) out.unshift(out.splice(idx, 1)[0]);
  }
  return out;
}

/** Build a fresh message object filled with the schema defaults. */
export function defaultMessageFromSchema(type: string, schema: MessageSchema): MidiMessage {
  const out: MidiMessage = { type };
  for (const [name, p] of Object.entries(schema.params)) {
    if (p.default !== undefined) out[name] = p.default;
    else if (p.type === "int") out[name] = p.min ?? 0;
    else if (p.type === "enum" && p.values?.length) out[name] = p.values[0];
    else if (p.type === "bool") out[name] = false;
    else out[name] = "";
  }
  return out;
}

/** Render a message's summary using its schema template, falling back to JSON. */
export function summarizeMessage(msg: MidiMessage, schema?: MessageSchema): string {
  if (msg.type === "kemper_morph") return `Morph position ${Math.round(Number(msg.value ?? 64) * 100 / 127)}%`;
  if (msg.type === "kemper_morph_trigger") return `Morph Button ${msg.state === "off" ? "release" : "press"}`;
  if (schema?.summary) {
    return schema.summary.replace(/\{(\w+)\}/g, (_, k) => String(msg[k] ?? ""));
  }
  const params = Object.entries(msg).filter(([k]) => k !== "type")
    .map(([k, v]) => `${k}=${v}`).join(" ");
  return `${msg.type}  ${params}`;
}


// --------------------- transport plumbing ---------------------

export interface PortInfo { name: string; kind: string; }
export interface PatchSummary {
  bank: number;
  slot: number;
  name: string;
  dirty: boolean;
  /** Explicit cross-bank links. The patches view uses this to draw
   *  connector lines between linked tiles. Optional - older firmware
   *  doesn't populate it. */
  linked_to?: Array<{ bank: number; slot: number }>;
}
export interface ProfileInfo { id: string; name: string; kind: string; color?: string | null; active: boolean; }

/** STATS reply: uptime and the firmware's MIDI, protocol and storage counters. */
export interface DeviceStats {
  uptime_ms: number;
  midi_rx_count: number;
  midi_tx_count: number;
  midi_tx_failed: number;
  queue_overflows: number;
  unsupported_messages: number;
  invalid_messages: number;
  protocol_errors: number;
  storage_errors: number;
  midi_events_dropped: number;
  storage_ready: boolean;
  /** Live expression-jack readings, when the firmware reports them. `raw` is
   * the ADC value 0..65535; `value` is the calibrated 0..127 the firmware
   * would send. `armed` is false until the input has moved (so a bare/parked
   * jack sends nothing); `present` is false when the presence probe finds no
   * pedal plugged - both optional. */
  expression?: Array<{ jack: number; raw: number; value: number;
                       armed?: boolean; present?: boolean }>;
}

/** tft.screensaver_effect values. Mix rotates through the other three. */
export const SCREENSAVER_EFFECTS = ["bounce", "breathe", "drift", "mix"] as const;
export type ScreensaverEffect = typeof SCREENSAVER_EFFECTS[number];
/** The effect actually on screen: the firmware never reports "mix". */
export type ScreensaverShownEffect = Exclude<ScreensaverEffect, "mix">;

export function isScreensaverEffect(value: unknown): value is ScreensaverEffect {
  return typeof value === "string" && (SCREENSAVER_EFFECTS as readonly string[]).includes(value);
}

export type FirmwareMessage =
  | { type: "ACK"; id?: string; fw?: string; received?: number }
  | { type: "CONTEXT"; id?: string; context: Record<string, unknown> }
  | { type: "ERROR"; id?: string; error: string; of?: string; detail?: string }
  | { type: "HUB_UPDATE"; id?: string; job?: string; phase: string;
      received?: number; size?: number; error?: string; detail?: string;
      backup?: string; release?: string; firmware_version?: string;
      sha256?: string; supported?: boolean; recovery_verified?: boolean; recovery_error?: string;
      kind?: string; version?: string | null }
  // Hub release and Pi self-update support (hub 0.8.6+, see lib/unified-update.ts),
  // and the Pi's radios for Stage's status icons (0.8.8+, see lib/hub-radios.ts).
  | { type: "HUB_INFO"; id?: string; version?: unknown; pi_update?: unknown; bluetooth?: unknown; wifi?: unknown }
  // Raspberry Pi startup logo (hub-local, see lib/boot-logo.ts).
  | { type: "HUB_BOOT_LOGO"; id?: string; supported?: boolean; custom?: boolean;
      early?: "applied" | "pending" | "unavailable" | "error"; error?: string; png?: string;
      upload?: string; received?: number; size?: number }
  // Raspberry Pi Wi-Fi (hub-local, see lib/pi-wifi.ts). An apply is answered
  // twice under one id: phase "applying", then the final status. Never carries
  // a password.
  | { type: "HUB_WIFI"; id?: string; phase?: string; supported?: boolean; mode?: string;
      hotspot?: { ssid?: string | null; country?: string | null } | null;
      client?: { ssid?: string | null } | null;
      connected?: boolean; busy?: boolean; error?: string | null }
  | { type: "DEVICE_INFO"; id?: string; fw: string; device: string; current: { bank: number; slot: number };
      profile?: string;
      /** Firmware 0.8+: the model's switch layout (see lib/hardware.ts parseHardware).
       * Absent on every earlier firmware, which only ran on the 10-switch Captain. */
      hardware?: unknown;
      /** REBOOT modes the firmware accepts, e.g. "bootloader". */
      reboot_modes?: string[];
      /** Firmware can execute a complete guarded tap via ACTIVATE_SWITCH. */
      stage_input?: boolean;
      /** Startup logo the TFT shows; absent when the firmware has none. */
      boot_logo?: "custom" | "default";
      /** Firmware has the TFT screensaver (tft.screensaver_*, SCREENSAVER_START). */
      screensaver?: boolean;
      /** Firmware has the footswitch shortcuts (device.json "shortcuts", see lib/shortcuts.ts). */
      shortcuts?: boolean;
      /** Fast-path subset used by Stage. Optional for pre-fast-path firmware. */
      bank_count?: number;
      preset_navigation?: Record<string, unknown>;
      tft_colors?: Record<string, unknown>;
      tft_labels?: Record<string, unknown> }
  | { type: "GLOBAL"; id?: string; device: Record<string, unknown> }
  | { type: "PATCH_LIST"; id?: string; patches: PatchSummary[] }
  | { type: "PATCH"; id?: string; bank: number; slot: number; patch: Patch;
      profile?: string; active_profile?: string }
  | { type: "SAVED"; id?: string; patches: Array<{ bank: number; slot: number }> }
  | { type: "DIRTY"; id?: string; patches: Array<{ bank: number; slot: number }> }
  | { type: "MANIFEST"; id?: string; core_messages: Record<string, MessageSchema>; plugins: Record<string, PluginManifestEntry> }
  | ({ type: "STATS"; id?: string } & DeviceStats)
  | { type: "PROFILE_LIST"; id?: string; profiles: ProfileInfo[]; active: string }
  // Current rig name (and best-effort colour) read from a device that can
  // report it (Kemper). `name` is the live rig name ("" if the device hasn't
  // broadcast one yet). `rig` is the flat rig index 1..125 the name belongs to
  // (null if unknown). `color` is a POSITION colour hint (the device does not
  // report a real per-rig colour) - may be null. `fresh` is true when the name
  // is tagged to the rig the device is currently on.
  | { type: "KEMPER_IDENTITY"; profile: string; status: "received" | "pending" | "unavailable"; raw: number[]; model: null; os_version: null; mode: null }
  | { type: "RIG_INFO"; id?: string; name: string; rig: number | null; color: string | null; fresh: boolean }
  // Screensaver state: unsolicited (no id) whenever it engages, wakes or the
  // shown effect changes, and as the GET_SCREENSAVER reply. `effect` is only
  // present while active.
  | { type: "SCREENSAVER"; id?: string; active: boolean; effect?: ScreensaverShownEffect }
  | { type: "EVENT"; event: string; [k: string]: unknown };


export const ACTION_KEYS_BY_MODE: Record<BindingMode, string[]> = {
  tap:             ["press"],
  latched:         ["toggle_on", "toggle_off"],
  momentary:       ["press", "release"],
  long_press_alt:  ["press", "long_press"],
  double_tap:      ["press", "double_tap"],
};


export async function listPorts(): Promise<PortInfo[]> {
  const serial = await invoke<PortInfo[]>("list_ports");
  const tcp = await invoke<PortInfo[]>("tcp_list_ports").catch(() => []);
  return [...serial, ...tcp];
}

export type DiscoveredHub = { name: string; host: string; tcp_port: number };
export async function discoverHubs(hint?: string): Promise<DiscoveredHub[]> {
  return invoke<DiscoveredHub[]>("discover_hubs", { hint: hint ?? null });
}

/** A device paired with this phone (Android). `bosun` marks the Raspberry Pi
 * hubs that Android knows offer the Bosun Bluetooth service. */
export type BluetoothDevice = { address: string; name: string; bosun: boolean };
export async function listBluetoothDevices(): Promise<BluetoothDevice[]> {
  return invoke<BluetoothDevice[]>("bt_list_devices");
}
export async function openBluetoothSettings(): Promise<void> {
  await invoke("bt_open_settings");
}

// Keep the successful transport through disconnect/reboot. Hub sessions
// (network or Bluetooth) must return to their Raspberry instead of probing
// this device's USB bus.
let _hubReconnect: { kind: "tcp" | "bt"; address: string } | null = null;
export async function tcpConnect(addr: string): Promise<void> {
  await invoke("tcp_connect", { addr });
  _hubReconnect = { kind: "tcp", address: addr };
}
/** Connects to the Raspberry Pi hub paired at `address` over Bluetooth. */
export async function bluetoothConnect(address: string): Promise<void> {
  await invoke("bt_connect", { address });
  _hubReconnect = { kind: "bt", address };
}

export async function reconnectLast(): Promise<string> {
  if (_hubReconnect !== null) {
    const { kind, address } = _hubReconnect;
    if (kind === "bt") await bluetoothConnect(address);
    else await tcpConnect(address);
    return `${kind}://${address}`;
  }
  return autoConnect();
}

// ---- USB-MIDI bridge (Kemper Player <-> pedal) ----
// Relays MIDI both ways so the bidirectional sync works without a separate
// bridge program. Separate from the CDC link.
export type BridgeStatus = {
  active: boolean;
  kemper_port: string | null;
  pedal_port: string | null;
};
export async function midiBridgeStart(kemper?: string, pedal?: string): Promise<BridgeStatus> {
  return invoke<BridgeStatus>("midi_bridge_start", { kemper: kemper ?? null, pedal: pedal ?? null });
}
export async function midiBridgeStop(): Promise<void> {
  await invoke("midi_bridge_stop");
}
export async function midiBridgeStatus(): Promise<BridgeStatus> {
  return invoke<BridgeStatus>("midi_bridge_status");
}
export async function connect(port: string): Promise<void> {
  await invoke("connect", { port });
  _hubReconnect = null;
}
export async function autoConnect(): Promise<string> {
  const port = await invoke<string>("auto_connect");
  _hubReconnect = null;
  return port;
}
export async function disconnect(): Promise<void> {
  // Unblock anyone still waiting on a response - the Rust side is about
  // to release the handle and won't deliver anything else.
  _failPending("explicit disconnect");
  await invoke("disconnect");
}
export async function isConnected(): Promise<boolean> {
  return invoke<boolean>("is_connected");
}

/** Wait for the firmware to come back online after a self-issued reboot
 * (SWITCH_PROFILE, REBOOT, etc). Reconnects the last transport within
 * `budgetMs` and verifies the link with a PING. Returns true on
 * success, false on timeout. Always force-disconnects first so a stale
 * Rust handle from before the reboot doesn't block the new connection.
 *
 * Use this from any flow that sends a reboot-causing command and needs
 * to keep talking to the pedal afterwards (export-across-profiles,
 * import-as-new-profile). The host-side disconnect/reconnect dance is
 * what the editor's UI uses too - the budget defaults are tuned to a
 * Captain cold boot (USB re-enumeration plus firmware init take a few
 * seconds). */
export async function waitForReboot(budgetMs = 15000): Promise<boolean> {
  // Signal "connecting" to the editor shell so the topbar connection
  // pill shows the pulsing "Connecting…" indicator while we retry.
  // The shell tracks a counter so concurrent waitForReboot calls
  // don't deactivate each other prematurely.
  try { window.dispatchEvent(new CustomEvent("bosun-connecting", { detail: { active: true } })); } catch {}
  try {
    const deadline = Date.now() + budgetMs;
    // Initial wait so the pedal has time to actually drop the USB CDC -
    // attempting autoConnect immediately just races the still-alive
    // handle.
    await new Promise(r => setTimeout(r, 1500));
    let waitMs = 700;
    while (Date.now() < deadline) {
      try { await disconnect(); } catch {}
      try {
        await reconnectLast();
        // Confirm liveness with a PING - autoConnect's own probe only
        // checks the CDC layer, not that the firmware is responding to
        // protocol messages.
        try {
          await sendAndAwait({ type: "PING" }, 1500);
          // Tell the editor shell to re-sync: the Rust side is
          // connected again, but App.svelte's `connected` state was
          // flipped to false by the disconnect event during reboot.
          // The shell listens for this and refetches the world.
          try { window.dispatchEvent(new CustomEvent("connection-resynced")); } catch {}
          return true;
        } catch { /* port up but firmware not ready - retry */ }
      } catch { /* port not back yet */ }
      await new Promise(r => setTimeout(r, waitMs));
      waitMs = Math.min(waitMs + 400, 2500);
    }
    return false;
  } finally {
    try { window.dispatchEvent(new CustomEvent("bosun-connecting", { detail: { active: false } })); } catch {}
  }
}
async function send(message: object): Promise<void> {
  try {
    await invoke("send_command", { line: JSON.stringify(message) });
  } catch (e) {
    const msg = String(e);
    // Both "not connected" (Rust pre-check) and "write: ..." (port died
    // mid-write - Rust's send_command marks the handle dead and surfaces
    // the OS error) indicate the connection is gone. Fire the event for
    // either so the UI doesn't keep firing commands at a dead port.
    if (msg.includes("not connected") || msg.startsWith("write:") || msg.includes("write: ")) {
      try { window.dispatchEvent(new CustomEvent("rust-disconnected", { detail: msg })); } catch {}
    }
    throw e;
  }
}

/** Fail-fast all in-flight sendAndAwait promises. Called when we detect
 *  the connection died, so the UI doesn't have to wait per-call timeouts
 *  before unblocking. Each resolver sees an ERROR and rejects its promise. */
function _failPending(reason: string): void {
  _connectionGeneration++;
  _patchListRefresh = null;
  if (_pending.size === 0) return;
  for (const [id, cb] of _pending) {
    try {
      cb({ type: "ERROR", id, error: "disconnected", detail: reason } as FirmwareMessage);
    } catch {}
  }
  _pending.clear();
}

if (typeof window !== "undefined") {
  window.addEventListener("rust-disconnected", (e) => {
    const detail = (e as CustomEvent).detail;
    _failPending("rust-disconnected: " + String(detail ?? ""));
  });
}

let _nextId = 1;
function nextId(): string { return String(_nextId++); }


// --------------------- request/response helper ---------------------

type PendingResolver = (msg: FirmwareMessage) => void;
const _pending = new Map<string, PendingResolver>();
let _connectionGeneration = 0;

/** A request reached the transport but no correlated response arrived before
 * its deadline.  For a write this is materially different from an explicit
 * firmware ERROR: the firmware may already have applied it and only the ACK
 * may have been lost.  Keep that distinction structured so callers never have
 * to parse an error string to decide whether resending is safe. */
export class FirmwareCommandTimeoutError extends Error {
  readonly commandType: string;
  readonly commandId: string;

  constructor(commandType: string, commandId: string) {
    super(`timeout: ${commandType}#${commandId}`);
    this.name = "FirmwareCommandTimeoutError";
    this.commandType = commandType;
    this.commandId = commandId;
  }
}

/** Set of subscribers receiving every firmware message after drain. */
const _firmwareSubscribers = new Set<(msg: FirmwareMessage) => void>();
/** Raw-line subscribers (used by debug listeners that want pre-parse text). */
const _firmwareRawSubscribers = new Set<(line: string) => void>();
let _doorbellListener: UnlistenFn | null = null;
let _doorbellSetup: Promise<void> | null = null;
let _draining = false;
let _drainPending = false;

async function _drainOnce(): Promise<void> {
  if (_draining) {
    _drainPending = true;
    return;
  }
  _draining = true;
  try {
    do {
      _drainPending = false;
      const lines = await invoke<string[]>("drain_inbox");
      for (const line of lines) {
        for (const sub of _firmwareRawSubscribers) {
          try { sub(line); }
          catch (error) { console.error("firmware raw subscriber failed:", error); }
        }
        let obj: FirmwareMessage | null = null;
        try { obj = JSON.parse(line) as FirmwareMessage; }
        catch { console.warn("non-json firmware line:", line); continue; }
        const id = (obj as { id?: string }).id;
        if (id && _pending.has(id)) {
          const cb = _pending.get(id)!;
          _pending.delete(id);
          cb(obj);
        }
        if (obj.type === "PATCH_LIST" && "offset" in obj) continue;
        for (const sub of _firmwareSubscribers) {
          try { sub(obj); }
          catch (error) { console.error("firmware subscriber failed:", error); }
        }
      }
    } while (_drainPending);
  } finally {
    _draining = false;
  }
}

async function _ensureDoorbell(): Promise<void> {
  if (_doorbellListener) return;
  if (!_doorbellSetup) {
    _doorbellSetup = (async () => {
      const unlisten = await listen("firmware-data-ready", () => { void _drainOnce(); });
      // A second setup should never win, but dispose it defensively rather
      // than leaking a native listener if the transport behaves unusually.
      if (_doorbellListener) unlisten();
      else _doorbellListener = unlisten;
      // Always drain once on subscribe in case the reader queued data before
      // we registered (e.g. across HMR reloads with a live serial handle).
      void _drainOnce();
    })().finally(() => { _doorbellSetup = null; });
  }
  await _doorbellSetup;
}

async function _ensureAwaitListener(): Promise<void> {
  await _ensureDoorbell();
}

/** Send a command and resolve on the matching `id` response. */
export async function sendAndAwait<T extends FirmwareMessage = FirmwareMessage>(
  message: { type: string; id?: string; [k: string]: unknown },
  timeoutMs = 5000,
): Promise<T> {
  if (message.type === "LIST_PATCHES" && message.limit === undefined) {
    const generation = _connectionGeneration;
    const result = await collectPatchCatalog(page => _sendAndAwait(page, timeoutMs, generation), message);
    if (generation !== _connectionGeneration) throw new Error("error: disconnected");
    if (result.paginated) publishPatchCatalog(result.message);
    return result.message as T;
  }
  return _sendAndAwait<T>(message, timeoutMs);
}

function publishPatchCatalog(message: FirmwareMessage): void {
  for (const sub of _firmwareSubscribers) {
    try { sub(message); } catch (error) { console.error("firmware subscriber failed:", error); }
  }
}

class FirmwareCommandResponseError extends Error {
  constructor(readonly response: Extract<FirmwareMessage, { type: "ERROR" }>) {
    super(`error: ${response.error ?? "unknown"}`);
  }
}

async function _sendAndAwait<T extends FirmwareMessage = FirmwareMessage>(
  message: { type: string; id?: string; [k: string]: unknown },
  timeoutMs: number,
  expectedGeneration?: number,
): Promise<T> {
  await _ensureAwaitListener();
  if (expectedGeneration !== undefined && expectedGeneration !== _connectionGeneration) {
    throw new Error("error: disconnected");
  }
  if (!message.id) message.id = nextId();
  const id = message.id!;
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => {
      _pending.delete(id);
      reject(new FirmwareCommandTimeoutError(message.type, id));
    }, timeoutMs);
    _pending.set(id, (msg) => {
      clearTimeout(timer);
      if (msg.type === "ERROR") {
        reject(new FirmwareCommandResponseError(msg));
      } else {
        resolve(msg as T);
      }
    });
    // Put correlation metadata before potentially large configuration data,
    // so a memory-constrained receiver can still identify a failed request.
    const { type: requestType, id: requestId, ...body } = message;
    invoke("send_command", { line: JSON.stringify({ type: requestType, id: requestId, ...body }) }).catch((e) => {
      clearTimeout(timer);
      _pending.delete(id);
      // Rust's send_command rejects with "not connected" when the
      // SerialHandle has been dropped (typically because the firmware
      // rebooted and the reader thread errored out). Fire a global
      // event so the App component can drop its `connected` flag and
      // offer a reconnect. We DON'T autoreconnect here - keeping it
      // explicit so the user knows what happened.
      const msg = String(e);
      if (msg.includes("not connected")) {
        try { window.dispatchEvent(new CustomEvent("rust-disconnected", { detail: msg })); } catch {}
      }
      reject(e);
    });
  });
}

export async function onFirmwareMessage(handler: (msg: FirmwareMessage) => void): Promise<UnlistenFn> {
  _firmwareSubscribers.add(handler);
  await _ensureDoorbell();
  return () => { _firmwareSubscribers.delete(handler); };
}

/** Subscribe to the raw line text as drained from the inbox (pre-JSON parse).
 *  Returns an unlisten function. Intended for debug instrumentation. */
export async function onFirmwareRawLine(handler: (line: string) => void): Promise<UnlistenFn> {
  _firmwareRawSubscribers.add(handler);
  await _ensureDoorbell();
  return () => { _firmwareRawSubscribers.delete(handler); };
}
export async function onDisconnected(handler: () => void): Promise<UnlistenFn> {
  return listen("firmware-disconnected", handler);
}

/** Android only: the I/O thread entered stall-recovery (closing and
 *  reopening the port, waiting for the pedal to re-enumerate if its USB
 *  device went away - see serial/android.rs). The link is briefly down but
 *  the backend is healing itself; unlike onDisconnected, nothing here
 *  should call disconnect() (that would race the recovery thread). Fires
 *  on desktop too but never triggers there - desktop.rs never emits it. */
export async function onReconnecting(handler: () => void): Promise<UnlistenFn> {
  return listen("firmware-reconnecting", handler);
}

/** Android only: pairs with onReconnecting - the stall-recovery episode
 *  finished and the sentinel sync succeeded again. */
export async function onReconnected(handler: () => void): Promise<UnlistenFn> {
  return listen("firmware-reconnected", handler);
}

function sameJsonValue(left: unknown, right: unknown): boolean {
  if (left === right) return true;
  if (!left || !right || typeof left !== "object" || typeof right !== "object") return false;
  if (Array.isArray(left) || Array.isArray(right)) {
    return Array.isArray(left) && Array.isArray(right) && left.length === right.length &&
      left.every((value, index) => sameJsonValue(value, right[index]));
  }
  const a = left as Record<string, unknown>, b = right as Record<string, unknown>;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(key =>
    Object.prototype.hasOwnProperty.call(b, key) && sameJsonValue(a[key], b[key]));
}

async function putGlobal(device: Record<string, unknown>): Promise<Extract<FirmwareMessage, { type: "ACK" }>> {
  const snapshot = JSON.parse(JSON.stringify(device)) as Record<string, unknown>;
  try {
    const result = await sendAndAwait({ type: "PUT_GLOBAL", device: snapshot }, 12000);
    if (result.type !== "ACK") throw new Error("Unexpected response while saving the configuration.");
    return result;
  } catch (error) {
    if (!(error instanceof FirmwareCommandTimeoutError)) throw error;
    // A lost/delayed ACK does not prove the write failed. Check what the
    // Captain now reports, without repeating a write whose outcome is unknown.
    try {
      const current = await sendAndAwait({ type: "GET_GLOBAL" }, 10000);
      if (current.type === "GLOBAL" && sameJsonValue(snapshot, current.device)) return { type: "ACK" };
    } catch { /* Keep the original save failure if verification also fails. */ }
    error.message += ". Save could not be confirmed. Check the Captain connection before trying again.";
    throw error;
  }
}

/** Engage the screensaver now (a Settings preview, also when the timeout is 0).
 * Without `effect` the pedal uses its configured one. Rejects with
 * "error: update_lock" while an update runs; firmware without a screensaver
 * answers "error: unknown_type". */
async function startScreensaver(effect?: ScreensaverEffect): Promise<void> {
  const reply = await sendAndAwait({ type: "SCREENSAVER_START", ...(effect ? { effect } : {}) }, 4000);
  if (reply.type !== "ACK") throw new Error("Unexpected response while starting the screensaver.");
}

/** Read the screensaver state without waking it. */
async function getScreensaver(): Promise<{ active: boolean; effect?: ScreensaverShownEffect }> {
  const reply = await sendAndAwait({ type: "GET_SCREENSAVER" }, 4000);
  if (reply.type !== "SCREENSAVER") throw new Error("Unexpected response while reading the screensaver.");
  const active = reply.active === true;
  const effect: unknown = reply.effect;
  return active && isScreensaverEffect(effect) && effect !== "mix" ? { active, effect } : { active };
}

type PatchListRefresh = { generation: number; promise: Promise<void> };
let _patchListRefresh: PatchListRefresh | null = null;
let _patchListRevision = 0;

function listPatches(): Promise<void> {
  _patchListRevision++;
  if (_patchListRefresh) return _patchListRefresh.promise;
  const generation = _connectionGeneration;
  const refresh: PatchListRefresh = { generation, promise: Promise.resolve() };
  _patchListRefresh = refresh;
  refresh.promise = refreshPatchList(refresh).catch(error => {
    // Explicit ERROR replies already reach App's error handler. Local
    // timeout/transport failures have no reply, but must also be visible.
    if (!(error instanceof FirmwareCommandResponseError) && generation === _connectionGeneration) {
      try { window.dispatchEvent(new CustomEvent("bosun-toast", { detail: {
        level: "error", message: `The patch list could not be refreshed: ${String(error)}. Try Refresh list.`,
      } })); } catch {}
    }
    throw error;
  });
  // Existing UI events also call this without awaiting it. Errors are already
  // presented above/on the message bus; observing them prevents a second,
  // unhandled rejection while awaited callers still receive the rejection.
  void refresh.promise.catch(() => {});
  return refresh.promise;
}

async function refreshPatchList(refresh: PatchListRefresh): Promise<void> {
  const { generation } = refresh;
  const deadline = Date.now() + 20000;
  try {
    while (true) {
      if (generation !== _connectionGeneration) throw new Error("error: disconnected");
      const revision = _patchListRevision;
      const catalog = await collectPatchCatalog(page => _sendAndAwait(page, Math.max(1, Math.min(10000, deadline - Date.now())), generation));
      if (generation !== _connectionGeneration) throw new Error("error: disconnected");
      if (catalog.paginated) publishPatchCatalog(catalog.message);
      if (generation !== _connectionGeneration) throw new Error("error: disconnected");
      if (revision === _patchListRevision) return;
      // A save/discard/refresh arrived while this read was in flight. Its
      // snapshot may predate that mutation: one fresh, sequential read is due.
      if (Date.now() >= deadline) throw new Error("Patch list refresh did not settle in time.");
    }
  } finally {
    // Stop accepting coalesced requests before this promise settles. A new
    // refresh in a settlement microtask must not join an already-finished run.
    if (_patchListRefresh === refresh) _patchListRefresh = null;
  }
}


export const cmd = {
  getDeviceInfo:  () => send({ type: "GET_DEVICE_INFO", id: nextId() }),
  getGlobal:      () => send({ type: "GET_GLOBAL",      id: nextId() }),
  putGlobal,
  getManifest:    () => send({ type: "GET_MANIFEST",    id: nextId() }),
  // Awaited variant for the retry watchdog (App.svelte): the manifest is by
  // far the largest response in the protocol, so a busy/contended link can
  // legitimately take well past the default 5 s. The watchdog needs to know
  // when THIS specific attempt actually settles (arrived or genuinely timed
  // out) before firing another - the fire-and-forget `getManifest` above
  // gives no such signal, which is what let the naive fixed-4s-clock retry
  // loop pile up overlapping GET_MANIFEST requests under load (2026-08-15):
  // each one costs the firmware a full manifest re-send, competing for the
  // same main-loop time as USB-MIDI servicing, so retrying blind made a slow
  // link slower and could plausibly starve MIDI processing outright.
  getManifestAwait: () => sendAndAwait<{ type: "MANIFEST"; id?: string; core_messages: Record<string, MessageSchema>; plugins: Record<string, PluginManifestEntry> }>(
                    { type: "GET_MANIFEST" }, 10000),
  getContext:     () => send({ type: "GET_CONTEXT",    id: nextId() }),
  morphControl:   (target: { bank: number; slot: number; profile: string; generation: number },
                    action: "position" | "trigger", percent?: number) =>
                    sendAndAwait({ type: "MORPH_CONTROL", ...target, action,
                      ...(action === "position" ? { percent } : {}) }, 3000),
  listPatches,
  getPatch:       (bank: number, slot: number) => send({ type: "GET_PATCH", id: nextId(), bank, slot }),
  switchPatch:    (bank: number, slot: number) => send({ type: "SWITCH_PATCH",    id: nextId(), bank, slot }),
  deletePatch:    (bank: number, slot: number) => send({ type: "DELETE_PATCH",    id: nextId(), bank, slot }),
  putBinding:     (bank: number, slot: number, binding: Binding) =>
                    send({ type: "PUT_BINDING", id: nextId(), bank, slot, binding }),
  putPatch:       (bank: number, slot: number, patch: Patch) =>
                    send({ type: "PUT_PATCH", id: nextId(), bank, slot, patch }),
  // SAVE_NOW / DISCARD scope: omit bank/slot to act on every dirty
  // patch (the global toolbar's behavior); pass a specific bank+slot
  // to scope to a single patch (the per-patch buttons in the editor).
  saveNow:        (bank?: number, slot?: number) =>
                    send({ type: "SAVE_NOW", id: nextId(),
                           ...(bank !== undefined ? { bank, slot } : {}) }),
  discard:        (bank?: number, slot?: number) =>
                    send({ type: "DISCARD", id: nextId(),
                           ...(bank !== undefined ? { bank, slot } : {}) }),
  getDirty:       () => send({ type: "GET_DIRTY",       id: nextId() }),
  reboot:         () => send({ type: "REBOOT", id: nextId() }),
  // Firmware 0.8+: persist the pedal model (lib/hardware.ts ids). The firmware
  // restarts normally when the model differs; `reboot` reports whether it will.
  setHardware:    (model: string) =>
                    sendAndAwait<{ type: "ACK"; model?: string; reboot?: boolean }>(
                      { type: "SET_HARDWARE", model }, 4000),
  getStats:       () => sendAndAwait<{ type: "STATS" } & DeviceStats>({ type: "STATS" }, 6000),

  // ----- screensaver (DEVICE_INFO.screensaver) -----
  startScreensaver,
  getScreensaver,

  // ----- profiles -----
  listProfiles:   () => sendAndAwait<{ type: "PROFILE_LIST"; profiles: ProfileInfo[]; active: string }>(
                          { type: "LIST_PROFILES" }, 4000),
  // `color` is an optional hex swatch (e.g. "#6fd99b"). Passed through when
  // set; firmware that predates color support simply ignores the extra field.
  createProfile:  (profile_id: string, name: string, kind: string, color?: string) =>
                    sendAndAwait({ type: "CREATE_PROFILE", profile_id, name, kind,
                                   ...(color ? { color } : {}) }, 4000),
  switchProfile:  (profile_id: string) =>
                    sendAndAwait({ type: "SWITCH_PROFILE", profile_id }, 4000),
  deleteProfile:  (profile_id: string) =>
                    sendAndAwait({ type: "DELETE_PROFILE", profile_id }, 4000),
  renameProfile:  (profile_id: string, name: string) =>
                    sendAndAwait({ type: "RENAME_PROFILE", profile_id, name }, 4000),

  // ----- device rig info (Kemper) -----
  // Read the current rig name (and best-effort position colour) from a device
  // that can report it. Routes to the active plugin on the firmware; ERRORs
  // ("no_rig_info") when the active profile has no such device. `request` asks
  // the device to refresh; pass false to read only the firmware's cache.
  getRigInfo:     (request = true) =>
                    sendAndAwait<{ type: "RIG_INFO"; name: string; rig: number | null; color: string | null; fresh: boolean }>(
                      { type: "GET_RIG_INFO", request }, 3000),

  // ----- MIDI monitor -----
  // Stream inbound/outbound MIDI to the editor as "midi" EVENTs. Gated: the
  // firmware only emits while this is on, so it stays off during normal use
  // and is enabled just while the monitor panel is open.
  setMidiMonitor: (on: boolean) => sendAndAwait<{ type: "ACK"; on: boolean }>(
                          { type: "SET_MIDI_MONITOR", on }, 3000),
};

export function patchIdOf(bank: number, slot: number): string {
  return `${String(bank).padStart(2,"0")}/${String(slot).padStart(2,"0")}`;
}


const _debouncers = new Map<string, ReturnType<typeof setTimeout>>();

export function debouncedPutBinding(
  bank: number, slot: number, binding: Binding, key: string, ms = 300,
): void {
  const existing = _debouncers.get(key);
  if (existing) clearTimeout(existing);
  _debouncers.set(key, setTimeout(() => {
    cmd.putBinding(bank, slot, binding);
    _debouncers.delete(key);
  }, ms));
}


// --------------------- test-only introspection ---------------------
// Read-only sizes of the module's internal bookkeeping maps/sets. Used by
// the endurance/leak tests to assert these structures return to baseline
// (no unbounded growth) after churn. This getter is a pure observer: it
// never mutates state and has no effect on runtime behavior. Kept out of
// the public transport surface deliberately - it exists only so tests can
// prove the absence of leaks without reaching into module internals via
// hacks. Do not use from application code.
export function __getInternalSizes(): {
  pending: number;
  subscribers: number;
  rawSubscribers: number;
  debouncers: number;
} {
  return {
    pending: _pending.size,
    subscribers: _firmwareSubscribers.size,
    rawSubscribers: _firmwareRawSubscribers.size,
    debouncers: _debouncers.size,
  };
}
