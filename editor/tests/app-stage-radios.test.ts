import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/svelte";
import App from "../src/App.svelte";

// Stage in the App shows the Raspberry Pi's Bluetooth and Wi-Fi on a Pi
// session by polling HUB_INFO (the App gets no hub status frames). The real
// protocol transport carries the requests: send_command and the drain/doorbell
// path are faked here, so the HUB_INFO traffic and its replies are the actual
// wire messages. Firmware bootstrap reads are stubbed.
const mocks = vi.hoisted(() => ({
  invoke: vi.fn(),
  lifecycle: vi.fn(),
  readNetworkBootstrap: vi.fn(),
  detectPedal: vi.fn(),
  listeners: new Map<string, () => void>(),
  cmd: {
    getDeviceInfo: vi.fn(), getManifest: vi.fn(), getManifestAwait: vi.fn(),
    listProfiles: vi.fn(), listPatches: vi.fn(), getDirty: vi.fn(),
    getGlobal: vi.fn(), getStats: vi.fn(), getPatch: vi.fn(), getContext: vi.fn(),
  },
}));

vi.mock("@tauri-apps/api/core", () => ({ invoke: mocks.invoke }));
vi.mock("@tauri-apps/api/event", () => ({
  listen: vi.fn(async (event: string, handler: () => void) => {
    mocks.listeners.set(event, handler);
    return () => {};
  }),
}));
vi.mock("../src/lib/network-bootstrap", () => ({ readNetworkBootstrap: mocks.readNetworkBootstrap }));
vi.mock("../src/lib/protocol", async (importOriginal) => ({
  ...await importOriginal<typeof import("../src/lib/protocol")>(),
  cmd: mocks.cmd,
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

type Request = { type: string; id: string };
let backendConnected = false;
let inbox: string[] = [];
let hubInfo: (request: Request) => Record<string, unknown> | null;
const requests: Request[] = [];

const HOTSPOT = { mode: "hotspot", ssid: "Bosun-RPi3" };
const radioPolls = () => requests.filter((request) => request.type === "HUB_INFO");

function deliver(message: Record<string, unknown>) {
  inbox.push(JSON.stringify(message));
  mocks.listeners.get("firmware-data-ready")?.();
}

beforeEach(() => {
  backendConnected = false;
  inbox = [];
  requests.length = 0;
  hubInfo = () => ({ type: "HUB_INFO", version: "0.8.8", pi_update: true,
    bluetooth: { pairing: 240, clients: 0 }, wifi: HOTSPOT });
  localStorage.setItem("BOSUN_ONBOARDED", "1");
  localStorage.setItem("BOSUN_CONNECTION", JSON.stringify({ mode: "network", host: "bosun-hub.local", port: "9876" }));
  mocks.invoke.mockReset().mockImplementation(async (command: string, args?: { line?: string }) => {
    if (command === "is_connected") return backendConnected;
    if (command === "tcp_connect") { backendConnected = true; return; }
    if (command === "auto_connect") { backendConnected = true; return "COM9"; }
    if (command === "disconnect") { backendConnected = false; return; }
    if (["discover_hubs", "list_ports", "tcp_list_ports"].includes(command)) return [];
    if (command === "midi_bridge_status") return { active: false, kemper_port: null, pedal_port: null };
    if (command === "drain_inbox") { const lines = inbox; inbox = []; return lines; }
    if (command === "send_command") {
      const request = JSON.parse(args!.line!) as Request;
      requests.push(request);
      const reply = request.type === "HUB_INFO" ? hubInfo(request) : { type: "ACK" };
      if (reply) setTimeout(() => deliver({ ...reply, id: request.id }), 5);
      return;
    }
    return null;
  });
  mocks.lifecycle.mockReset().mockImplementation(() => () => {});
  mocks.readNetworkBootstrap.mockReset().mockResolvedValue({ profiles: [], active: null });
  mocks.detectPedal.mockReset().mockResolvedValue({ bootloader_drive: null, circuitpy_drive: null, usb_pedal_present: false });
  for (const command of Object.values(mocks.cmd)) command.mockReset().mockResolvedValue({});
  mocks.cmd.listProfiles.mockResolvedValue({ profiles: [] });
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function connectedApp(title: string) {
  vi.useFakeTimers();
  render(App);
  await vi.waitFor(() => expect(mocks.lifecycle).toHaveBeenCalledOnce());
  await vi.advanceTimersByTimeAsync(200);
  expect(screen.getByTitle(title)).toBeInTheDocument();
}

async function openStage() {
  await fireEvent.click(screen.getByText("Stage", { selector: ".navitem .lbl" }));
  await vi.advanceTimersByTimeAsync(50);
}

describe("App Stage on a Raspberry Pi session", () => {
  it("polls HUB_INFO while Stage shows and shows the Pi's radios", async () => {
    await connectedApp("Connected on tcp://bosun-hub.local:9876");
    await vi.advanceTimersByTimeAsync(20_000);
    expect(radioPolls()).toHaveLength(0); // only Stage asks

    await openStage();
    expect(radioPolls()).toHaveLength(1);
    expect(radioPolls()[0].id).toMatch(/^stage-radio-\d+$/);
    expect(screen.getByRole("img", { name: "Bluetooth on, pairing open 4 min" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "Hotspot Bosun-RPi3" })).toBeInTheDocument();

    hubInfo = () => ({ type: "HUB_INFO", version: "0.8.8", pi_update: true,
      bluetooth: { pairing: 0, clients: 1 }, wifi: { mode: "client", ssid: "HomeNet" } });
    await vi.advanceTimersByTimeAsync(5_000);
    expect(radioPolls()).toHaveLength(2);
    expect(screen.getByRole("img", { name: "Bluetooth on, 1 app connected" })).toHaveClass("stage__radio--active");
    expect(screen.getByRole("img", { name: "Wi-Fi HomeNet" })).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(10_000);
    expect(radioPolls()).toHaveLength(4);

    // Leaving Stage stops asking and forgets them.
    await fireEvent.click(screen.getByRole("button", { name: "Exit Stage" }));
    await vi.advanceTimersByTimeAsync(30_000);
    expect(radioPolls()).toHaveLength(4);
    expect(document.querySelector(".stage__radios")).toBeNull();

    // Opening Stage again asks at once.
    hubInfo = () => ({ type: "HUB_INFO", version: "0.8.8", pi_update: true, bluetooth: null, wifi: null });
    await openStage();
    expect(radioPolls()).toHaveLength(5);
    expect(document.querySelector(".stage__radios")).toBeNull();
    // The polling stays out of the App's log.
    expect(JSON.stringify((window as unknown as { __app: { lastLog: unknown } }).__app.lastLog ?? null))
      .not.toContain("HUB_INFO");
  });

  it("hides the radios when the hub stops answering, and shows them again when it answers", async () => {
    await connectedApp("Connected on tcp://bosun-hub.local:9876");
    await openStage();
    expect(screen.getByRole("img", { name: "Hotspot Bosun-RPi3" })).toBeInTheDocument();
    const answer = hubInfo;
    hubInfo = () => null; // no reply: the 4 s timeout
    await vi.advanceTimersByTimeAsync(5_000 + 4_100);
    expect(document.querySelector(".stage__radios")).toBeNull();
    hubInfo = answer;
    await vi.advanceTimersByTimeAsync(5_100);
    expect(screen.getByRole("img", { name: "Hotspot Bosun-RPi3" })).toBeInTheDocument();
    expect(document.querySelector(".toast")).toBeNull();
  });

  it("stops asking a hub that cannot report its radios, without a toast", async () => {
    // An older hub forwards HUB_INFO to the Captain, which refuses it.
    hubInfo = () => ({ type: "ERROR", error: "unknown_type", of: "HUB_INFO" });
    await connectedApp("Connected on tcp://bosun-hub.local:9876");
    await openStage();
    expect(radioPolls()).toHaveLength(1);
    // An error toast would stay for 8 s: look right after the refusal.
    expect(document.querySelector(".toast")).toBeNull();
    await vi.advanceTimersByTimeAsync(30_000);
    expect(radioPolls()).toHaveLength(1);
    expect(document.querySelector(".stage__radios")).toBeNull();
    expect(screen.getByRole("button", { name: "Exit Stage" })).toBeInTheDocument();
  });

  it("forgets the radios when the session ends", async () => {
    await connectedApp("Connected on tcp://bosun-hub.local:9876");
    await openStage();
    expect(document.querySelector(".stage__radios")).not.toBeNull();
    const polls = radioPolls().length;
    await fireEvent.click(screen.getByRole("button", { name: "Exit Stage" }));
    await fireEvent.click(screen.getByText("Disconnect", { selector: ".navitem .lbl" }));
    await vi.advanceTimersByTimeAsync(20_000);
    expect(radioPolls()).toHaveLength(polls);
    expect(document.querySelector(".stage__radios")).toBeNull();
  });
});

describe("App Stage over USB", () => {
  it("never asks HUB_INFO and shows no radios", async () => {
    localStorage.setItem("BOSUN_CONNECTION", JSON.stringify({ mode: "usb", host: "", port: "9876" }));
    await connectedApp("Connected on COM9");
    await openStage();
    await vi.advanceTimersByTimeAsync(20_000);
    expect(screen.getByRole("button", { name: "Exit Stage" })).toBeInTheDocument();
    expect(radioPolls()).toHaveLength(0);
    expect(document.querySelector(".stage__radios")).toBeNull();
  });
});
