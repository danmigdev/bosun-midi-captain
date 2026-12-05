import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ sendAndAwait: vi.fn(), onFirmwareMessage: vi.fn(), unlisten: vi.fn() }));
vi.mock("../src/lib/protocol", () => ({
  sendAndAwait: mocks.sendAndAwait, onFirmwareMessage: mocks.onFirmwareMessage,
}));

import {
  BUSY_MESSAGE, LOST_MESSAGE, NO_RESULT_MESSAGE, WIFI_STATUS_TIMEOUT_MS,
  applyHubWifi, countryProblem, hasStoredPassword, hubWifiStatus, parseWifiStatus, passwordProblem,
  ssidProblem, unsupportedWifi, wifiRequestProblems, type WifiStatus,
} from "../src/lib/pi-wifi";

type Message = Record<string, any>;
let subscribers: Array<(message: Message) => void> = [];
const emit = (message: Message) => { for (const subscriber of [...subscribers]) subscriber(message); };

const HOTSPOT_STATUS = {
  type: "HUB_WIFI", supported: true, mode: "hotspot", hotspot: { ssid: "Bosun", country: "IT" },
  client: { ssid: null }, connected: true, busy: false, error: null,
};
const status = (overrides: Partial<WifiStatus> = {}): WifiStatus => ({
  supported: true, mode: "hotspot", hotspot: { ssid: "Bosun", country: "IT" }, client: { ssid: "Home" },
  connected: true, busy: false, error: null, ...overrides,
});

/** The hub: "applying" at once (also seen by subscribers, as the drain loop does). */
function hubApplies() {
  mocks.sendAndAwait.mockImplementation(async (message: Message) => {
    const reply = { type: "HUB_WIFI", id: message.id, phase: "applying" };
    emit(reply);
    return reply;
  });
}
const sentId = () => mocks.sendAndAwait.mock.calls[0][0].id as string;

beforeEach(() => {
  subscribers = [];
  mocks.sendAndAwait.mockReset();
  mocks.unlisten.mockReset();
  mocks.onFirmwareMessage.mockReset().mockImplementation(async (handler: (message: Message) => void) => {
    subscribers.push(handler);
    return () => { mocks.unlisten(); subscribers = subscribers.filter(item => item !== handler); };
  });
});

describe("HUB_WIFI status", () => {
  it("asks the hub and reads the reply", async () => {
    mocks.sendAndAwait.mockResolvedValue({ ...HOTSPOT_STATUS, id: "5" });
    await expect(hubWifiStatus()).resolves.toEqual({
      supported: true, mode: "hotspot", hotspot: { ssid: "Bosun", country: "IT" }, client: { ssid: null },
      connected: true, busy: false, error: null,
    });
    expect(mocks.sendAndAwait).toHaveBeenCalledWith({ type: "HUB_WIFI", action: "status" }, WIFI_STATUS_TIMEOUT_MS);
  });

  it("reads missing or odd fields as unknown", () => {
    expect(parseWifiStatus({ type: "HUB_WIFI", supported: true, mode: "mesh", hotspot: null, error: "" } as any)).toEqual({
      supported: true, mode: null, hotspot: { ssid: null, country: null }, client: { ssid: null },
      connected: false, busy: false, error: null,
    });
    expect(parseWifiStatus({ type: "HUB_WIFI" } as any).supported).toBe(false);
  });

  it.each(["error: unknown_type", "error: maintenance_busy"])(
    "treats a forwarded ERROR (%s) from an older hub as unsupported", async (error) => {
      mocks.sendAndAwait.mockRejectedValue(new Error(error));
      await expect(hubWifiStatus()).resolves.toEqual(unsupportedWifi());
    });

  it("treats another reply type as unsupported", async () => {
    mocks.sendAndAwait.mockResolvedValue({ type: "ACK" });
    await expect(hubWifiStatus()).resolves.toMatchObject({ supported: false });
  });

  it.each(["error: disconnected", "timeout: HUB_WIFI#3"])("keeps %s as an error", async (error) => {
    mocks.sendAndAwait.mockRejectedValue(new Error(error));
    await expect(hubWifiStatus()).rejects.toThrow(error);
  });
});

describe("Wi-Fi validation", () => {
  it("limits the network name to 1..32 bytes without control characters", () => {
    expect(ssidProblem("", "hotspot name")).toBe("Enter the hotspot name.");
    expect(ssidProblem("x".repeat(32), "hotspot name")).toBeNull();
    expect(ssidProblem("x".repeat(33), "network name")).toMatch(/^The network name is too long/);
    // 16 letters of 2 bytes each fit, 17 do not.
    expect(ssidProblem("é".repeat(16), "network name")).toBeNull();
    expect(ssidProblem("é".repeat(17), "network name")).toMatch(/too long/);
    expect(ssidProblem("Home\nNet", "network name")).toBe("The network name cannot contain control characters.");
    expect(ssidProblem("Café Wi-Fi 5G", "network name")).toBeNull();
  });

  it("limits the password to 8..63 printable ASCII characters", () => {
    expect(passwordProblem("1234567")).toBe("The password must be 8 to 63 characters.");
    expect(passwordProblem("12345678")).toBeNull();
    expect(passwordProblem("a b!~#$%^&*()".padEnd(63, "x"))).toBeNull();
    expect(passwordProblem("x".repeat(64))).toBe("The password must be 8 to 63 characters.");
    expect(passwordProblem("pässwörd123")).toMatch(/^Use only unaccented letters/);
    expect(passwordProblem("tab\tpassword")).toMatch(/^Use only unaccented letters/);
  });

  it("wants the country as two capital letters", () => {
    expect(countryProblem("IT")).toBeNull();
    for (const country of ["it", "ITA", "I", "I1", ""]) expect(countryProblem(country)).toMatch(/two capital letters/);
  });

  it("lets a request keep a stored password", () => {
    expect(hasStoredPassword(status(), "hotspot", "Renamed")).toBe(true);
    expect(hasStoredPassword(status({ hotspot: { ssid: null, country: null } }), "hotspot", "Bosun")).toBe(false);
    expect(hasStoredPassword(status(), "client", "Home")).toBe(true);
    expect(hasStoredPassword(status(), "client", "Other")).toBe(false);
    expect(hasStoredPassword(null, "client", "Home")).toBe(false);
  });

  it("lists every problem of a request", () => {
    expect(wifiRequestProblems({ mode: "off" }, null)).toEqual([]);
    expect(wifiRequestProblems({ mode: "hotspot", ssid: "", country: "it", password: "short" })).toEqual([
      "Enter the hotspot name.", "The password must be 8 to 63 characters.",
      "Enter the country as two capital letters, for example US or IT.",
    ]);
    expect(wifiRequestProblems({ mode: "hotspot", ssid: "Stage", country: "IT" }, status())).toEqual([]);
    expect(wifiRequestProblems({ mode: "hotspot", ssid: "Stage", country: "IT" }, unsupportedWifi()))
      .toEqual(["Enter a password for the hotspot."]);
    expect(wifiRequestProblems({ mode: "client", ssid: "Home" }, status())).toEqual([]);
    expect(wifiRequestProblems({ mode: "client", ssid: "Neighbour" }, status()))
      .toEqual(["Enter the password of this network."]);
    // Without a status, only the format is checked.
    expect(wifiRequestProblems({ mode: "client", ssid: "Neighbour" })).toEqual([]);
  });
});

describe("HUB_WIFI apply", () => {
  it("sends each mode with only its own fields", async () => {
    mocks.sendAndAwait.mockImplementation(async (message: Message) => ({ ...HOTSPOT_STATUS, id: message.id }));
    await applyHubWifi({ mode: "hotspot", ssid: "Bosun", password: "secret123", country: "IT" });
    await applyHubWifi({ mode: "client", ssid: "Home" });
    await applyHubWifi({ mode: "off" });
    const sent = mocks.sendAndAwait.mock.calls.map(([message]) => message);
    expect(sent[0]).toEqual({ type: "HUB_WIFI", id: expect.stringMatching(/^wifi-/), action: "apply",
                              mode: "hotspot", ssid: "Bosun", password: "secret123", country: "IT" });
    expect(sent[1]).toEqual({ type: "HUB_WIFI", id: expect.any(String), action: "apply", mode: "client", ssid: "Home" });
    expect(sent[2]).toEqual({ type: "HUB_WIFI", id: expect.any(String), action: "apply", mode: "off" });
    expect(new Set(sent.map(message => message.id)).size).toBe(3);
  });

  it("reports applying, then resolves with the final status under the same id", async () => {
    hubApplies();
    const onApplying = vi.fn();
    const result = applyHubWifi({ mode: "client", ssid: "Home", password: "homepass1" }, { onApplying });
    await vi.waitFor(() => expect(onApplying).toHaveBeenCalledOnce());
    emit({ type: "HUB_WIFI", id: "someone-else", supported: true, mode: "off" });
    emit({ type: "HUB_WIFI", id: sentId(), supported: true, mode: "client", hotspot: { ssid: "Bosun", country: "IT" },
           client: { ssid: "Home" }, connected: true, busy: false, error: null });
    await expect(result).resolves.toMatchObject({ mode: "client", client: { ssid: "Home" }, connected: true, error: null });
    expect(mocks.unlisten).toHaveBeenCalledOnce();
  });

  it("resolves with the Pi's error when the change failed and was rolled back", async () => {
    hubApplies();
    const onApplying = vi.fn();
    const result = applyHubWifi({ mode: "client", ssid: "Home", password: "wrongpass" }, { onApplying });
    await vi.waitFor(() => expect(onApplying).toHaveBeenCalled());
    emit({ ...HOTSPOT_STATUS, id: sentId(), error: "wrong password" });
    await expect(result).resolves.toMatchObject({ mode: "hotspot", error: "wrong password" });
  });

  it("rejects a final ERROR", async () => {
    hubApplies();
    const onApplying = vi.fn();
    const result = applyHubWifi({ mode: "off" }, { onApplying });
    await vi.waitFor(() => expect(onApplying).toHaveBeenCalled());
    emit({ type: "ERROR", id: sentId(), error: "helper_failed", of: "HUB_WIFI" });
    await expect(result).rejects.toThrow("The Raspberry Pi refused the change: helper_failed.");
  });

  it("returns an immediate refusal without waiting", async () => {
    mocks.sendAndAwait.mockImplementation(async (message: Message) =>
      ({ ...HOTSPOT_STATUS, id: message.id, error: "no stored password for this network" }));
    const onApplying = vi.fn();
    await expect(applyHubWifi({ mode: "client", ssid: "Other" }, { onApplying }))
      .resolves.toMatchObject({ error: "no stored password for this network" });
    expect(onApplying).not.toHaveBeenCalled();
  });

  it.each([
    ["a busy status", async (message: Message) => ({ ...HOTSPOT_STATUS, id: message.id, busy: true })],
    ["a busy ERROR", async () => { throw new Error("error: busy"); }],
  ])("explains %s", async (_case, reply) => {
    mocks.sendAndAwait.mockImplementation(reply);
    await expect(applyHubWifi({ mode: "off" })).rejects.toThrow(BUSY_MESSAGE);
  });

  it("uses the detail of an ERROR reply", async () => {
    mocks.sendAndAwait.mockImplementation(async (message: Message) => {
      emit({ type: "ERROR", id: message.id, of: "HUB_WIFI", error: "invalid", detail: "country must be two letters" });
      throw new Error("error: invalid");
    });
    await expect(applyHubWifi({ mode: "hotspot", ssid: "Bosun", country: "IT" }))
      .rejects.toThrow("The Raspberry Pi refused the change: country must be two letters.");
  });

  it.each([
    ["error: unknown_type", "Update the Raspberry Pi software"],
    ["timeout: HUB_WIFI#9", "The Raspberry Pi did not answer."],
    ["error: disconnected", LOST_MESSAGE],
  ])("explains %s", async (error, text) => {
    mocks.sendAndAwait.mockRejectedValue(new Error(error));
    await expect(applyHubWifi({ mode: "off" })).rejects.toThrow(text);
    expect(mocks.unlisten).toHaveBeenCalledOnce();
  });

  it("gives up when the final status never comes", async () => {
    hubApplies();
    await expect(applyHubWifi({ mode: "off" }, { timeoutMs: 20 })).rejects.toThrow(NO_RESULT_MESSAGE);
    expect(mocks.unlisten).toHaveBeenCalledOnce();
  });

  it("stops waiting when the connection is lost", async () => {
    hubApplies();
    const abort = new AbortController();
    const onApplying = vi.fn();
    const result = applyHubWifi({ mode: "off" }, { onApplying, signal: abort.signal });
    await vi.waitFor(() => expect(onApplying).toHaveBeenCalled());
    abort.abort();
    await expect(result).rejects.toThrow(LOST_MESSAGE);
  });

  it("refuses an invalid request before contacting the hub", async () => {
    await expect(applyHubWifi({ mode: "client", ssid: "Home", password: "short" }))
      .rejects.toThrow("The password must be 8 to 63 characters.");
    expect(mocks.onFirmwareMessage).not.toHaveBeenCalled();
    expect(mocks.sendAndAwait).not.toHaveBeenCalled();
  });
});
