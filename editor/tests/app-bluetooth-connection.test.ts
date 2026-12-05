import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import App from "../src/App.svelte";

// The Android app reaching the Raspberry Pi hub over Bluetooth. The real
// protocol transport functions stay, so the assertions cover the
// App -> bluetoothConnect -> Tauri command path; only firmware data,
// subscriptions and the platform are stubbed.
const mocks = vi.hoisted(() => ({
  invoke: vi.fn(),
  detectPedal: vi.fn(),
  lifecycle: vi.fn(),
  onFirmwareMessage: vi.fn(),
  onDisconnected: vi.fn(),
  readNetworkBootstrap: vi.fn(),
  cmd: {
    getDeviceInfo: vi.fn(), getManifest: vi.fn(), getManifestAwait: vi.fn(),
    listProfiles: vi.fn(), listPatches: vi.fn(), getDirty: vi.fn(),
    getGlobal: vi.fn(), getStats: vi.fn(),
  },
}));

vi.mock("../src/lib/platform", () => ({ IS_ANDROID: true }));
vi.mock("@tauri-apps/api/core", () => ({ invoke: mocks.invoke }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
vi.mock("../src/lib/network-bootstrap", () => ({ readNetworkBootstrap: mocks.readNetworkBootstrap }));
vi.mock("../src/lib/protocol", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/protocol")>(),
  cmd: mocks.cmd,
  onFirmwareMessage: mocks.onFirmwareMessage,
  onFirmwareRawLine: vi.fn(async () => () => {}),
  onDisconnected: mocks.onDisconnected,
  onReconnecting: vi.fn(async () => () => {}),
  onReconnected: vi.fn(async () => () => {}),
}));
vi.mock("../src/lib/installer", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/installer")>(),
  detectPedal: mocks.detectPedal,
}));
vi.mock("../src/lib/android-lifecycle", () => ({
  onLifecycleChange: mocks.lifecycle,
  onBackButton: vi.fn(() => () => {}),
  saveSessionState: vi.fn(),
  restoreSessionState: vi.fn(() => null),
}));

const PI = { address: "B8:27:EB:00:00:01", name: "bosun", bosun: true };
let backendConnected = false;

function saveConnection(btAddress: string, btName = "bosun") {
  localStorage.setItem("BOSUN_CONNECTION", JSON.stringify({
    mode: "bluetooth", host: "", port: "9876", btAddress, btName,
  }));
}

const calls = (name: string) => mocks.invoke.mock.calls.filter(([command]) => command === name);

beforeEach(() => {
  backendConnected = false;
  localStorage.setItem("BOSUN_ONBOARDED", "1");
  mocks.invoke.mockReset().mockImplementation(async (command: string) => {
    if (command === "is_connected") return backendConnected;
    if (command === "bt_connect") { backendConnected = true; return; }
    if (command === "bt_list_devices") return [PI];
    if (command === "disconnect") { backendConnected = false; return; }
    if (command === "list_ports" || command === "tcp_list_ports") return [];
    if (command === "auto_connect") throw new Error("No USB pedal connected");
    if (command === "midi_bridge_status") return { active: false, kemper_port: null, pedal_port: null };
    if (command === "midi_bridge_start") return { active: true, kemper_port: "k", pedal_port: "p" };
    throw new Error(`Unexpected IPC: ${command}`);
  });
  mocks.detectPedal.mockReset().mockResolvedValue({ bootloader_drive: null, circuitpy_drive: null, usb_pedal_present: false });
  mocks.lifecycle.mockReset().mockImplementation(() => () => {});
  mocks.onFirmwareMessage.mockReset().mockImplementation(async () => () => {});
  mocks.onDisconnected.mockReset().mockImplementation(async () => () => {});
  mocks.readNetworkBootstrap.mockReset().mockResolvedValue({ profiles: [], active: null });
  for (const command of Object.values(mocks.cmd)) command.mockReset().mockResolvedValue({});
  mocks.cmd.listProfiles.mockResolvedValue({ profiles: [] });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("App over Bluetooth to the Raspberry Pi", () => {
  it("reconnects to the saved Pi at startup as a hub session, without the phone's MIDI bridge", async () => {
    saveConnection(PI.address);
    vi.useFakeTimers();
    render(App);
    await vi.waitFor(() => expect(mocks.lifecycle).toHaveBeenCalledOnce());
    await vi.advanceTimersByTimeAsync(5000);
    expect(calls("bt_connect")).toEqual([["bt_connect", { address: PI.address }]]);
    expect(screen.getByTitle(`Connected on bt://${PI.address}`)).toBeInTheDocument();
    // The hub bootstrap, not the USB one: the Pi serves cached state.
    expect(mocks.readNetworkBootstrap).toHaveBeenCalledOnce();
    // The Pi owns the Captain and Kemper MIDI; the phone must not bridge.
    expect(calls("midi_bridge_start")).toHaveLength(0);
    expect(calls("auto_connect")).toHaveLength(0);
  });

  it("recovers a dropped Bluetooth link over Bluetooth", async () => {
    saveConnection(PI.address);
    vi.useFakeTimers();
    render(App);
    await vi.waitFor(() => expect(mocks.lifecycle).toHaveBeenCalledOnce());
    await vi.advanceTimersByTimeAsync(100);
    backendConnected = false;
    mocks.onDisconnected.mock.calls[0][0]();
    await vi.advanceTimersByTimeAsync(2500);
    expect(screen.getByTitle(`Connected on bt://${PI.address}`)).toBeInTheDocument();
    expect(calls("bt_connect")).toHaveLength(2);
    expect(mocks.readNetworkBootstrap).toHaveBeenCalledTimes(2);
    expect(calls("tcp_connect")).toHaveLength(0);
    expect(calls("auto_connect")).toHaveLength(0);
  });

  it("waits for a device choice, then connects to the selected Pi", async () => {
    saveConnection("");
    render(App);
    await waitFor(() => expect(mocks.lifecycle).toHaveBeenCalledOnce());
    expect(calls("bt_connect")).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Raspberry Pi (Bluetooth)" })).toHaveAttribute("aria-pressed", "true");

    const connect = screen.getByRole("button", { name: "Connect", exact: true });
    await fireEvent.click(connect);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Select the Raspberry Pi"));
    expect(calls("bt_connect")).toHaveLength(0);

    await fireEvent.click(await screen.findByRole("button", { name: "bosun Bosun hub" }));
    await fireEvent.click(connect);
    await waitFor(() => expect(screen.getByTitle(`Connected on bt://${PI.address}`)).toBeInTheDocument());
    expect(calls("bt_connect")).toEqual([["bt_connect", { address: PI.address }]]);
    expect(JSON.parse(localStorage.getItem("BOSUN_CONNECTION")!)).toMatchObject({
      mode: "bluetooth", btAddress: PI.address, btName: "bosun",
    });
  });

  it("shows why a Bluetooth connection failed", async () => {
    saveConnection(PI.address);
    const implementation = mocks.invoke.getMockImplementation()!;
    let refuse = false;
    mocks.invoke.mockImplementation(async (name: string, args?: unknown) => {
      if (name === "bt_connect" && refuse) {
        throw "Cannot reach bosun over Bluetooth. Check that the Raspberry Pi is on and nearby.";
      }
      return implementation(name, args);
    });
    refuse = true;
    render(App);
    await waitFor(() => expect(mocks.lifecycle).toHaveBeenCalledOnce());
    // The silent startup attempt failed; the user retries explicitly.
    await waitFor(() => expect(screen.getByRole("button", { name: "Connect", exact: true })).toBeEnabled());
    await fireEvent.click(screen.getByRole("button", { name: "Connect", exact: true }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Cannot reach bosun over Bluetooth"));
  });
});
