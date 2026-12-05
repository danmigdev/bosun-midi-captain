// The Raspberry Pi's own radios for Stage's status icons. The hub reports the
// same two objects in its HUB status frames (the Pi kiosk, kiosk/ws-link.ts)
// and in its HUB_INFO reply (the App on a Pi session, which polls it):
//   "bluetooth": {"pairing": <s left in the pairing window>, "clients": <n>}
//     while the Bluetooth service is ready;
//   "wifi": {"mode": "hotspot"|"client", "ssid": <string|null>, "clients": <n>}
//     while the Pi's Wi-Fi is on and up; clients are the app and browser
//     Stage sessions that reached the hub through it.
// Each is absent (or null) otherwise. No protocol import here: ws-link, which
// the kiosk's protocol transport is built on, uses these parsers too.

/** The Pi's Bluetooth editing service while it is ready. */
export type HubBluetooth = { pairing: number; clients: number };
/** The Pi's Wi-Fi while it is on and up: its own hotspot, or a home network. */
export type HubWifi = { mode: "hotspot" | "client"; ssid: string | null; clients: number };
export type HubRadios = { bluetooth: HubBluetooth | null; wifi: HubWifi | null };

export const NO_RADIOS: HubRadios = Object.freeze({ bluetooth: null, wifi: null }) as HubRadios;

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : null;
}

function count(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? Math.floor(value) : 0;
}

/** Present means ready; odd counts read as none. */
export function parseHubBluetooth(value: unknown): HubBluetooth | null {
  const fields = record(value);
  return fields ? { pairing: count(fields.pairing), clients: count(fields.clients) } : null;
}

/** Only a mode Stage can draw counts as up. */
export function parseHubWifi(value: unknown): HubWifi | null {
  const fields = record(value);
  if (!fields || (fields.mode !== "hotspot" && fields.mode !== "client")) return null;
  return {
    mode: fields.mode,
    ssid: typeof fields.ssid === "string" && fields.ssid ? fields.ssid : null,
    // Hubs before this count send none: shown as not in use.
    clients: count(fields.clients),
  };
}

export function parseHubRadios(message: unknown): HubRadios {
  const fields = record(message);
  return { bluetooth: parseHubBluetooth(fields?.bluetooth), wifi: parseHubWifi(fields?.wifi) };
}

export function sameHubBluetooth(a: HubBluetooth | null, b: HubBluetooth | null): boolean {
  return a === b || (!!a && !!b && a.pairing === b.pairing && a.clients === b.clients);
}

export function sameHubWifi(a: HubWifi | null, b: HubWifi | null): boolean {
  return a === b || (!!a && !!b && a.mode === b.mode && a.ssid === b.ssid && a.clients === b.clients);
}

/** Whole minutes for the pairing badge: "5m" for 241-300 s, never 0 while open. */
export function pairingMinutes(seconds: number): number {
  return seconds > 0 ? Math.ceil(seconds / 60) : 0;
}

/** Screen-reader name of the Bluetooth icon, e.g. "Bluetooth on, pairing open 4 min". */
export function bluetoothLabel(bluetooth: HubBluetooth, minutesLeft: number): string {
  const parts = ["Bluetooth on"];
  if (bluetooth.clients > 0) {
    parts.push(`${bluetooth.clients} ${bluetooth.clients === 1 ? "app" : "apps"} connected`);
  }
  if (minutesLeft > 0) parts.push(`pairing open ${minutesLeft} min`);
  return parts.join(", ");
}

/** Screen-reader name of the Wi-Fi icon, e.g. "Hotspot Bosun-RPi3, 1 device connected". */
export function wifiLabel(wifi: HubWifi): string {
  const name = wifi.mode === "hotspot"
    ? (wifi.ssid ? `Hotspot ${wifi.ssid}` : "Hotspot on")
    : (wifi.ssid ? `Wi-Fi ${wifi.ssid}` : "Wi-Fi connected");
  if (wifi.clients <= 0) return name;
  return `${name}, ${wifi.clients} ${wifi.clients === 1 ? "device" : "devices"} connected`;
}

/** HUB_INFO requests from Stage's polling carry this id prefix (kept out of the App log). */
export const RADIO_POLL_ID_PREFIX = "stage-radio-";

type Send = (message: { type: string; id?: string }, timeoutMs: number) => Promise<{ type: string }>;

/**
 * Ask the hub for both radios (HUB_INFO). Resolves `null` when the hub cannot
 * report them: a 0.8.6/0.8.7 hub answers without them, an older one forwards
 * HUB_INFO to the Captain, which refuses it. Any other failure, such as a
 * timeout, reads as both off. Never rejects.
 */
export async function queryHubRadios(send: Send, id: string, timeoutMs = 4000): Promise<HubRadios | null> {
  try {
    const reply = await send({ type: "HUB_INFO", id }, timeoutMs);
    if (reply.type !== "HUB_INFO") return NO_RADIOS;
    if (!("bluetooth" in reply) && !("wifi" in reply)) return null;
    return parseHubRadios(reply);
  } catch (error) {
    const response = (error as { response?: { error?: unknown } } | null)?.response;
    return response?.error === "unknown_type" ? null : NO_RADIOS;
  }
}
