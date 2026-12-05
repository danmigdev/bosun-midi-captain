/** "bluetooth" reaches the Raspberry Pi hub over Bluetooth (Android only). */
export type ConnectionMode = "usb" | "network" | "bluetooth";
export type ConnectionSettings = {
  mode: ConnectionMode;
  host: string;
  port: string;
  /** The paired Raspberry Pi chosen for Bluetooth, and its name for display. */
  btAddress: string;
  btName: string;
};

const STORAGE_KEY = "BOSUN_CONNECTION";
const MODES: readonly ConnectionMode[] = ["usb", "network", "bluetooth"];
const BT_ADDRESS = /^[0-9A-F]{2}(?::[0-9A-F]{2}){5}$/;
const defaults = (): ConnectionSettings => ({ mode: "usb", host: "", port: "9876", btAddress: "", btName: "" });

export function readConnectionSettings(): ConnectionSettings {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null");
    if (value && MODES.includes(value.mode)) {
      const btAddress = typeof value.btAddress === "string" && BT_ADDRESS.test(value.btAddress)
        ? value.btAddress : "";
      return {
        mode: value.mode,
        host: typeof value.host === "string" ? value.host.slice(0, 253) : "",
        port: typeof value.port === "string" ? value.port.slice(0, 5) : "9876",
        btAddress,
        btName: btAddress && typeof value.btName === "string" ? value.btName.slice(0, 248) : "",
      };
    }
  } catch { /* Storage may be unavailable in a restricted WebView. */ }
  return defaults();
}

export function saveConnectionSettings(settings: ConnectionSettings): void {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(settings)); } catch {}
}

/** A connection through the Raspberry Pi hub, over the network or Bluetooth:
 * the Pi owns the Captain's USB and MIDI. */
export function isHubEndpoint(port: string): boolean {
  return port.startsWith("tcp://") || port.startsWith("bt://");
}

/** Validate before opening a socket; bracket IPv6 for Rust's SocketAddr parser. */
export function networkAddress(hostInput: string, portInput: string): string {
  const host = hostInput.trim().replace(/^\[([^\]]+)\]$/, "$1");
  const port = portInput.trim();
  if (!host) throw new Error("Enter the Raspberry Pi IP address or hostname.");
  if (!/^\d{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535) {
    throw new Error("Enter a port between 1 and 65535 (usually 9876).");
  }
  if (host.includes(":")) {
    try {
      // URL validates IPv6 syntax without performing any network request.
      new URL(`http://[${host}]:${Number(port)}/`);
      return `[${host}]:${Number(port)}`;
    } catch {
      throw new Error("Enter an IP address or hostname only; use the Port field for the port.");
    }
  }
  if (host.length > 253 || !host.split(".").every(label =>
    /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/i.test(label))) {
    throw new Error("Enter a valid IP address or hostname, without a URL or path.");
  }
  if (/^[\d.]+$/.test(host) &&
      (host.split(".").length !== 4 || host.split(".").some(octet => Number(octet) > 255))) {
    throw new Error("Enter a valid IP address, such as 192.168.1.100.");
  }
  return `${host}:${Number(port)}`;
}
