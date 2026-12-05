import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import { tick } from "svelte";
import PiWifi from "../../src/components/PiWifi.svelte";
import { BUSY_MESSAGE } from "../../src/lib/pi-wifi";

// The real lib/pi-wifi.ts over a fake hub: sendAndAwait answers the request,
// subscribers receive the final status of an apply (same id, sent later).
const mocks = vi.hoisted(() => ({ sendAndAwait: vi.fn(), onFirmwareMessage: vi.fn() }));
vi.mock("../../src/lib/protocol", () => ({
  sendAndAwait: mocks.sendAndAwait, onFirmwareMessage: mocks.onFirmwareMessage,
}));

type Message = Record<string, any>;
let subscribers: Array<(message: Message) => void> = [];
let hub: Message;
let applyReply: (message: Message) => Promise<Message>;
let applied: Message[];

const HOTSPOT = {
  type: "HUB_WIFI", supported: true, mode: "hotspot", hotspot: { ssid: "Bosun", country: "IT" },
  client: { ssid: "Home" }, connected: true, busy: false, error: null,
};
const SECRET = "s3cret-pass";

beforeEach(() => {
  subscribers = [];
  applied = [];
  hub = { ...HOTSPOT };
  applyReply = async (message) => ({ type: "HUB_WIFI", id: message.id, phase: "applying" });
  mocks.sendAndAwait.mockReset().mockImplementation(async (message: Message) => {
    if (message.action === "status") return { ...hub, id: "status" };
    applied.push({ ...message });
    return applyReply(message);
  });
  mocks.onFirmwareMessage.mockReset().mockImplementation(async (handler: (message: Message) => void) => {
    subscribers.push(handler);
    return () => { subscribers = subscribers.filter(item => item !== handler); };
  });
});
afterEach(() => cleanup());

/** The hub's final status for the pending apply. */
async function finish(reply: Message) {
  const id = applied[applied.length - 1].id;
  for (const subscriber of [...subscribers]) subscriber({ ...reply, id });
  await tick();
}

async function shown(props: Record<string, unknown> = {}) {
  render(PiWifi, { connected: true, networkSession: true, ...props });
  return screen.findByRole("heading", { name: "Raspberry Pi Wi-Fi" });
}

const statusRequests = () => mocks.sendAndAwait.mock.calls.filter(([message]) => message.action === "status").length;
const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const radio = (name: string) => screen.getByRole("radio", { name }) as HTMLInputElement;
const button = (name: string) => screen.getByRole("button", { name }) as HTMLButtonElement;
const alerts = () => screen.queryAllByRole("alert").map(alert => alert.textContent);

async function type(label: string, value: string) {
  await fireEvent.input(field(label), { target: { value } });
}
async function applyNow() {
  await fireEvent.click(button("Apply…"));
  await fireEvent.click(button("Apply now"));
}

describe("PiWifi gating", () => {
  it("stays hidden and silent outside a Raspberry Pi session", async () => {
    render(PiWifi, { connected: true, networkSession: false });
    await tick();
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
    expect(mocks.sendAndAwait).not.toHaveBeenCalled();
  });

  it("stays hidden and silent while disconnected", async () => {
    render(PiWifi, { connected: false, networkSession: true });
    await tick();
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
    expect(mocks.sendAndAwait).not.toHaveBeenCalled();
  });

  it("stays hidden when the hub reports Wi-Fi as unsupported", async () => {
    hub = { type: "HUB_WIFI", supported: false };
    render(PiWifi, { connected: true, networkSession: true });
    await waitFor(() => expect(statusRequests()).toBe(1));
    await tick();
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
  });

  it("stays hidden on an older hub that forwards HUB_WIFI to the Captain", async () => {
    mocks.sendAndAwait.mockRejectedValue(new Error("error: unknown_type"));
    render(PiWifi, { connected: true, networkSession: true });
    await waitFor(() => expect(statusRequests()).toBe(1));
    await tick();
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
  });

  it("shows on a supported hub after asking for its status", async () => {
    await shown();
    expect(mocks.sendAndAwait).toHaveBeenCalledExactlyOnceWith({ type: "HUB_WIFI", action: "status" }, expect.any(Number));
  });

  it("hides when the connection drops and reloads the status after a reconnect", async () => {
    const view = render(PiWifi, { connected: true, networkSession: true });
    await screen.findByRole("heading", { name: "Raspberry Pi Wi-Fi" });
    await view.rerender({ connected: false });
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
    hub = { ...HOTSPOT, mode: "off", connected: false };
    await view.rerender({ connected: true });
    expect(await screen.findByText("Now: Wi-Fi is off.")).toBeInTheDocument();
    expect(statusRequests()).toBe(2);
  });
});

describe("PiWifi status", () => {
  it("shows a running hotspot and fills its fields", async () => {
    await shown();
    expect(screen.getByText('Now: Hotspot "Bosun" is on.')).toBeInTheDocument();
    expect(radio("Hotspot")).toBeChecked();
    expect(field("Hotspot name")).toHaveValue("Bosun");
    expect(field("Country")).toHaveValue("IT");
    expect(field("Password")).toHaveValue("");
    expect(field("Password")).toHaveAttribute("type", "password");
    expect(screen.getByText("Leave empty to keep the current password.")).toBeInTheDocument();
  });

  it.each([
    [{ mode: "hotspot", connected: false }, 'Now: Hotspot "Bosun" is not running.', "Hotspot"],
    [{ mode: "client", connected: true }, 'Now: Home Wi-Fi: connected to "Home".', "Home Wi-Fi"],
    [{ mode: "client", connected: false }, 'Now: Home Wi-Fi "Home", not connected.', "Home Wi-Fi"],
    [{ mode: "off", connected: false }, "Now: Wi-Fi is off.", "Off"],
  ])("describes %j", async (state, line, mode) => {
    hub = { ...HOTSPOT, ...state };
    await shown();
    expect(screen.getByText(line)).toBeInTheDocument();
    expect(radio(mode)).toBeChecked();
  });

  it("shows the last error the Pi reported", async () => {
    hub = { ...HOTSPOT, error: "hostapd is not installed" };
    await shown();
    expect(screen.getByText("Last change failed: hostapd is not installed")).toBeInTheDocument();
  });

  it("lets the user toggle the password visibility", async () => {
    await shown();
    await fireEvent.click(screen.getByLabelText("Show password"));
    expect(field("Password")).toHaveAttribute("type", "text");
  });
});

describe("PiWifi validation", () => {
  it("checks the hotspot fields before asking for confirmation", async () => {
    await shown();
    await type("Hotspot name", "");
    await type("Password", "short");
    await type("Country", "I1");
    await fireEvent.click(button("Apply…"));
    expect(alerts()).toEqual([
      "Enter the hotspot name.",
      "The password must be 8 to 63 characters.",
      "Enter the country as two capital letters, for example US or IT.",
    ]);
    expect(screen.queryByRole("button", { name: "Apply now" })).not.toBeInTheDocument();
    await type("Hotspot name", "x".repeat(33));
    await type("Password", "pässwörd123");
    await type("Country", "it");
    expect(alerts()).toEqual([
      expect.stringMatching(/^The hotspot name is too long/),
      expect.stringMatching(/^Use only unaccented letters/),
    ]);
    expect(applied).toEqual([]);
  });

  it("asks for a hotspot password when none is stored", async () => {
    hub = { ...HOTSPOT, mode: "off", hotspot: { ssid: null, country: null } };
    await shown();
    await fireEvent.click(radio("Hotspot"));
    expect(screen.getByText("8 to 63 characters.")).toBeInTheDocument();
    await type("Hotspot name", "Bosun Stage");
    await type("Country", "GB");
    await fireEvent.click(button("Apply…"));
    expect(alerts()).toEqual(["Enter a password for the hotspot."]);
  });

  it("keeps the home network password only for the same network", async () => {
    hub = { ...HOTSPOT, mode: "client" };
    await shown();
    expect(field("Network name")).toHaveValue("Home");
    expect(screen.getByText("Leave empty to keep the current password.")).toBeInTheDocument();
    await type("Network name", "Venue");
    expect(screen.getByText("8 to 63 characters.")).toBeInTheDocument();
    await fireEvent.click(button("Apply…"));
    expect(alerts()).toEqual(["Enter the password of this network."]);
    await type("Network name", "");
    expect(alerts()).toEqual(["Enter the network name.", "Enter the password of this network."]);
    await type("Network name", "Home");
    expect(alerts()).toEqual([]);
    expect(button("Apply…")).toBeEnabled();
  });

  it("needs no fields to turn Wi-Fi off", async () => {
    await shown();
    await fireEvent.click(radio("Off"));
    expect(screen.queryByLabelText("Password")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Hotspot name")).not.toBeInTheDocument();
    await fireEvent.click(button("Apply…"));
    expect(screen.getByRole("group", { name: "Confirm the Wi-Fi change" })).toHaveTextContent(
      /turns its Wi-Fi off now.*Wi-Fi on\/off footswitch shortcut/);
  });
});

describe("PiWifi apply", () => {
  it("confirms, shows the applying state and then the final status", async () => {
    await shown();
    await type("Hotspot name", "Bosun Stage");
    await type("Password", SECRET);
    await type("Country", "gb");
    await fireEvent.click(button("Apply…"));
    expect(screen.getByRole("group", { name: "Confirm the Wi-Fi change" })).toHaveTextContent(
      /If this phone or computer reaches the Pi over Wi-Fi, the connection may drop/);
    await fireEvent.click(button("Apply now"));
    await screen.findByText(/The Raspberry Pi is changing its Wi-Fi. This can take up to a minute./);
    expect(applied).toEqual([{ type: "HUB_WIFI", id: expect.any(String), action: "apply", mode: "hotspot",
                               ssid: "Bosun Stage", password: SECRET, country: "GB" }]);
    expect(button("Applying…")).toBeDisabled();
    expect(field("Hotspot name")).toBeDisabled();
    expect(radio("Off")).toBeDisabled();
    expect(field("Password")).toHaveValue("");

    await finish({ ...HOTSPOT, hotspot: { ssid: "Bosun Stage", country: "GB" } });
    expect(await screen.findByText("Wi-Fi settings applied.")).toBeInTheDocument();
    expect(screen.getByText('Now: Hotspot "Bosun Stage" is on.')).toBeInTheDocument();
    expect(screen.queryByText(/This can take up to a minute/)).not.toBeInTheDocument();
    expect(button("Apply…")).toBeEnabled();
    expect(field("Country")).toHaveValue("GB");
  });

  it("joins a home network, keeping its stored password", async () => {
    hub = { ...HOTSPOT, mode: "hotspot" };
    await shown();
    await fireEvent.click(radio("Home Wi-Fi"));
    expect(field("Network name")).toHaveValue("Home");
    await applyNow();
    await waitFor(() => expect(applied).toHaveLength(1));
    expect(applied[0]).toEqual({ type: "HUB_WIFI", id: expect.any(String), action: "apply", mode: "client", ssid: "Home" });
    await finish({ ...HOTSPOT, mode: "client", connected: true });
    expect(await screen.findByText('Now: Home Wi-Fi: connected to "Home".')).toBeInTheDocument();
  });

  it("sends nothing when the confirmation is cancelled", async () => {
    await shown();
    await fireEvent.click(radio("Off"));
    await fireEvent.click(button("Apply…"));
    await fireEvent.click(button("Cancel"));
    expect(screen.queryByRole("group", { name: "Confirm the Wi-Fi change" })).not.toBeInTheDocument();
    expect(applied).toEqual([]);
  });

  it("reports a failed change and shows the Wi-Fi the Pi went back to", async () => {
    await shown();
    await fireEvent.click(radio("Home Wi-Fi"));
    await type("Network name", "Venue");
    await type("Password", SECRET);
    await applyNow();
    await screen.findByText(/This can take up to a minute/);
    await finish({ ...HOTSPOT, error: "wrong password." });
    expect(await screen.findByRole("alert")).toHaveTextContent("The change failed: wrong password.");
    expect(screen.getByText('Now: Hotspot "Bosun" is on.')).toBeInTheDocument();
    expect(screen.queryByText(/Last change failed/)).not.toBeInTheDocument();
    // The form keeps the attempt, without the password.
    expect(field("Network name")).toHaveValue("Venue");
    expect(field("Password")).toHaveValue("");
  });

  it("shows a refusal from the hub", async () => {
    applyReply = async () => { throw new Error("error: invalid"); };
    await shown();
    await fireEvent.click(radio("Off"));
    await applyNow();
    expect(await screen.findByRole("alert")).toHaveTextContent("The Raspberry Pi refused the change: invalid.");
    expect(button("Apply…")).toBeEnabled();
  });

  it("explains that another change is running", async () => {
    applyReply = async (message) => ({ ...HOTSPOT, id: message.id, busy: true });
    await shown();
    await fireEvent.click(radio("Off"));
    await applyNow();
    expect(await screen.findByRole("alert")).toHaveTextContent(BUSY_MESSAGE);
  });

  it("stops waiting when the connection drops during the change", async () => {
    const view = render(PiWifi, { connected: true, networkSession: true });
    await screen.findByRole("heading", { name: "Raspberry Pi Wi-Fi" });
    await fireEvent.click(radio("Off"));
    await applyNow();
    await screen.findByText(/This can take up to a minute/);
    await view.rerender({ connected: false });
    await waitFor(() => expect(subscribers).toHaveLength(0));
    expect(screen.queryByRole("heading", { name: "Raspberry Pi Wi-Fi" })).not.toBeInTheDocument();
  });
});

describe("PiWifi busy", () => {
  it("blocks Apply while the Pi is changing its Wi-Fi, until a refresh shows it done", async () => {
    hub = { ...HOTSPOT, busy: true };
    await shown();
    expect(screen.getByText("The Raspberry Pi is changing its Wi-Fi…")).toBeInTheDocument();
    expect(button("Apply…")).toBeDisabled();
    hub = { ...HOTSPOT, mode: "off", connected: false };
    await fireEvent.click(button("Refresh"));
    expect(await screen.findByText("Now: Wi-Fi is off.")).toBeInTheDocument();
    expect(screen.queryByText("The Raspberry Pi is changing its Wi-Fi…")).not.toBeInTheDocument();
    expect(button("Apply…")).toBeEnabled();
    // Untouched, the form follows the change made elsewhere.
    expect(radio("Off")).toBeChecked();
  });

  it("reports a refresh that gets no answer", async () => {
    await shown();
    mocks.sendAndAwait.mockRejectedValue(new Error("timeout: HUB_WIFI#4"));
    await fireEvent.click(button("Refresh"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The Raspberry Pi did not answer.");
    expect(screen.getByText('Now: Hotspot "Bosun" is on.')).toBeInTheDocument();
  });
});

describe("PiWifi password handling", () => {
  function leaks(): string[] {
    const places: string[] = [];
    const storage = (store: Storage) => Array.from({ length: store.length }, (_, i) => {
      const key = store.key(i)!;
      return `${key}=${store.getItem(key)}`;
    }).join("\n");
    if (storage(localStorage).includes(SECRET)) places.push("localStorage");
    if (storage(sessionStorage).includes(SECRET)) places.push("sessionStorage");
    if (document.body.innerHTML.includes(SECRET)) places.push("page");
    if ((field("Password")?.value ?? "") === SECRET) places.push("field");
    return places;
  }

  it.each([
    ["a successful", { ...HOTSPOT }],
    ["a failed", { ...HOTSPOT, error: "hostapd did not start" }],
  ])("keeps no copy of the password after %s change", async (_case, final) => {
    const consoleSpies = (["log", "info", "warn", "error", "debug"] as const)
      .map(method => vi.spyOn(console, method).mockImplementation(() => {}));
    await shown();
    await fireEvent.click(screen.getByLabelText("Show password"));
    await type("Password", SECRET);
    expect(leaks()).toContain("field");
    await applyNow();
    expect(leaks()).toEqual([]);
    expect(field("Password")).toHaveAttribute("type", "password");
    await screen.findByText(/This can take up to a minute/);
    await finish(final);
    await screen.findByText(final.error ? /The change failed/ : "Wi-Fi settings applied.");
    expect(leaks()).toEqual([]);
    for (const spy of consoleSpies) {
      for (const call of spy.mock.calls) expect(JSON.stringify(call)).not.toContain(SECRET);
    }
  });

  it("clears the password when the mode changes", async () => {
    await shown();
    await type("Password", SECRET);
    await fireEvent.click(radio("Home Wi-Fi"));
    expect(field("Password")).toHaveValue("");
    await fireEvent.click(radio("Hotspot"));
    expect(field("Password")).toHaveValue("");
  });
});
