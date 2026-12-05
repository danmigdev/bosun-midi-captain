import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/svelte";
import Settings from "../../src/components/Settings.svelte";
import { CAPTAIN_10, MINI_6 } from "../../src/lib/hardware";
import { readPair, shortcutProblems, withShortcutDefaults } from "../../src/lib/shortcuts";

const commands = vi.hoisted(() => ({
  putGlobal: vi.fn(async (_device: Record<string, unknown>) => ({})),
  getGlobal: vi.fn(async () => ({})),
  getStats: vi.fn(async () => ({ expression: [] })),
  startScreensaver: vi.fn(async (_effect?: string) => {}),
}));
vi.mock("../../src/lib/protocol", async (original) => ({
  ...await original<typeof import("../../src/lib/protocol")>(), cmd: commands,
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
beforeEach(() => vi.clearAllMocks());

const HOLD = "Hold time (seconds)";
const select = (shortcut: string, which: "first" | "second") =>
  screen.getByLabelText(`${shortcut}: ${which} switch`) as HTMLSelectElement;
const hold = () => screen.getByLabelText(HOLD) as HTMLInputElement;
const saveButton = () => screen.getByRole("button", { name: "Save settings" }) as HTMLButtonElement;
const alerts = () => screen.queryAllByRole("alert").map(alert => alert.textContent);

async function choose(shortcut: string, first: string, second: string) {
  await fireEvent.change(select(shortcut, "first"), { target: { value: first } });
  await fireEvent.change(select(shortcut, "second"), { target: { value: second } });
}
async function save(): Promise<Record<string, any>> {
  await fireEvent.click(saveButton());
  await waitFor(() => expect(commands.putGlobal).toHaveBeenCalledOnce());
  return commands.putGlobal.mock.calls[0][0];
}

describe("Settings footswitch shortcuts capability", () => {
  it("are hidden and stored values left untouched on firmware without shortcuts", async () => {
    const stored = { hold_seconds: 40, bluetooth_pairing: ["A"], future: true };
    render(Settings, { device: { shortcuts: stored } });
    expect(screen.queryByRole("heading", { name: "Footswitch shortcuts" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText(HOLD)).not.toBeInTheDocument();
    const saved = await save();
    expect(saved.shortcuts).toEqual(stored);
  });

  it("never add the key for firmware without shortcuts", async () => {
    render(Settings, { device: {} });
    const saved = await save();
    expect(saved).not.toHaveProperty("shortcuts");
  });

  it("default to a 2 s hold and both shortcuts off", async () => {
    render(Settings, { device: {}, shortcuts: true });
    expect(screen.getByRole("heading", { name: "Footswitch shortcuts" })).toBeInTheDocument();
    expect(hold()).toHaveValue(2);
    expect(hold()).toHaveAttribute("min", "1");
    expect(hold()).toHaveAttribute("max", "10");
    for (const shortcut of ["Bluetooth pairing", "Wi-Fi on/off"]) {
      expect(select(shortcut, "first")).toHaveValue("");
      expect(select(shortcut, "second")).toHaveValue("");
    }
    const saved = await save();
    expect(saved.shortcuts).toEqual({ hold_seconds: 2, bluetooth_pairing: [], wifi_toggle: [] });
  });

  it("explain that the switches' own actions still run and that a Raspberry Pi is needed", () => {
    render(Settings, { device: {}, shortcuts: true });
    expect(screen.getByText(/still run\s+their own actions while held, so pick two whose press is harmless/)).toBeInTheDocument();
    expect(screen.getByText(/need the Captain connected to a\s+Raspberry Pi with Bosun/)).toBeInTheDocument();
  });

  it("reseed when the firmware reports shortcuts after the config arrived", async () => {
    const view = render(Settings, { device: { shortcuts: { hold_seconds: 4, wifi_toggle: ["C", "D"] } } });
    expect(screen.queryByLabelText(HOLD)).not.toBeInTheDocument();
    await view.rerender({ shortcuts: true });
    expect(hold()).toHaveValue(4);
    expect(select("Wi-Fi on/off", "first")).toHaveValue("C");
    expect(select("Wi-Fi on/off", "second")).toHaveValue("D");
  });
});

describe("Settings footswitch shortcut pickers", () => {
  it("offer Off and the connected model's switches", () => {
    const view = render(Settings, { device: {}, shortcuts: true, hardware: CAPTAIN_10 });
    const options = () => [...select("Bluetooth pairing", "first").options].map(option => option.value);
    expect(options()).toEqual(["", ...CAPTAIN_10.switches]);
    expect(select("Bluetooth pairing", "first").options[0].textContent).toBe("Off");
    view.unmount();
    render(Settings, { device: {}, shortcuts: true, hardware: MINI_6 });
    expect(options()).toEqual(["", "1", "2", "3", "A", "B", "C"]);
  });

  it("show the stored pairs and hold time", () => {
    render(Settings, { device: { shortcuts: { hold_seconds: 5, bluetooth_pairing: ["up", "down"], wifi_toggle: ["1", "A"] } },
                       shortcuts: true });
    expect(hold()).toHaveValue(5);
    expect(select("Bluetooth pairing", "first")).toHaveValue("up");
    expect(select("Bluetooth pairing", "second")).toHaveValue("down");
    expect(select("Wi-Fi on/off", "first")).toHaveValue("1");
    expect(select("Wi-Fi on/off", "second")).toHaveValue("A");
    expect(alerts()).toEqual([]);
  });

  it("read malformed stored values as the firmware does", () => {
    render(Settings, { device: { shortcuts: { hold_seconds: 11, bluetooth_pairing: "A+B", wifi_toggle: ["A", "B", "C"] } },
                       shortcuts: true });
    expect(hold()).toHaveValue(2);
    expect(select("Bluetooth pairing", "first")).toHaveValue("");
    expect(select("Wi-Fi on/off", "first")).toHaveValue("");
  });

  it("save the chosen pairs and hold time, keeping unknown keys", async () => {
    render(Settings, { device: { shortcuts: { hold_seconds: 2, bluetooth_pairing: [], wifi_toggle: [], future_option: { x: 1 } },
                                 tft: { brightness: 60 } }, shortcuts: true });
    await fireEvent.input(hold(), { target: { value: "3" } });
    await choose("Bluetooth pairing", "up", "down");
    await choose("Wi-Fi on/off", "D", "down");
    const saved = await save();
    expect(saved.shortcuts).toEqual({
      hold_seconds: 3, bluetooth_pairing: ["up", "down"], wifi_toggle: ["D", "down"], future_option: { x: 1 },
    });
    expect(saved.tft.brightness).toBe(60);
  });

  it("turn a shortcut off when both selects go back to Off", async () => {
    render(Settings, { device: { shortcuts: { hold_seconds: 2, bluetooth_pairing: ["A", "B"], wifi_toggle: [] } }, shortcuts: true });
    await choose("Bluetooth pairing", "", "");
    const saved = await save();
    expect(saved.shortcuts.bluetooth_pairing).toEqual([]);
  });

  it("allow the two shortcuts to share one switch", async () => {
    render(Settings, { device: {}, shortcuts: true });
    await choose("Bluetooth pairing", "A", "B");
    await choose("Wi-Fi on/off", "B", "C");
    expect(alerts()).toEqual([]);
    const saved = await save();
    expect(saved.shortcuts).toMatchObject({ bluetooth_pairing: ["A", "B"], wifi_toggle: ["B", "C"] });
  });
});

describe("Settings footswitch shortcut validation", () => {
  it("refuses an incomplete pair", async () => {
    render(Settings, { device: {}, shortcuts: true });
    await fireEvent.change(select("Bluetooth pairing", "first"), { target: { value: "A" } });
    expect(alerts()).toContain("Bluetooth pairing: choose two switches, or set both to Off.");
    expect(saveButton()).toBeDisabled();
    expect(screen.getByText("Fix the footswitch shortcuts to save.")).toBeInTheDocument();
    // Only the second select set is incomplete too.
    await choose("Bluetooth pairing", "", "B");
    expect(alerts()).toContain("Bluetooth pairing: choose two switches, or set both to Off.");
    await fireEvent.change(select("Bluetooth pairing", "first"), { target: { value: "A" } });
    expect(alerts()).toEqual([]);
    expect(saveButton()).toBeEnabled();
    expect(screen.queryByText("Fix the footswitch shortcuts to save.")).not.toBeInTheDocument();
  });

  it("refuses the same switch twice", async () => {
    render(Settings, { device: {}, shortcuts: true });
    await choose("Wi-Fi on/off", "C", "C");
    expect(alerts()).toEqual(["Wi-Fi on/off: choose two different switches."]);
    expect(saveButton()).toBeDisabled();
  });

  it.each([
    ["in the same order", ["A", "B"]],
    ["in the other order", ["B", "A"]],
  ])("refuses the same pair for both shortcuts %s", async (_case, [first, second]) => {
    render(Settings, { device: {}, shortcuts: true });
    await choose("Bluetooth pairing", "A", "B");
    await choose("Wi-Fi on/off", first, second);
    expect(alerts()).toEqual([
      "Bluetooth pairing and Wi-Fi on/off use the same two switches. Choose a different pair for one of them.",
    ]);
    expect(saveButton()).toBeDisabled();
    await fireEvent.click(saveButton());
    expect(commands.putGlobal).not.toHaveBeenCalled();
  });

  it.each([
    ["above the range", "11"],
    ["below the range", "0"],
    ["a fraction", "2.5"],
    ["a cleared field", ""],
  ])("refuses a hold time %s", async (_case, typed) => {
    render(Settings, { device: {}, shortcuts: true });
    await fireEvent.input(hold(), { target: { value: typed } });
    expect(alerts()).toEqual(["Enter a hold time from 1 to 10 whole seconds."]);
    expect(saveButton()).toBeDisabled();
  });

  it("points at stored switches this pedal does not have", async () => {
    render(Settings, { device: { shortcuts: { bluetooth_pairing: ["up", "down"], wifi_toggle: ["1", "A"] } },
                       shortcuts: true, hardware: MINI_6 });
    const first = select("Bluetooth pairing", "first");
    expect(first).toHaveValue("up");
    expect(within(first).getByRole("option", { name: "up (not on this pedal)" })).toBeInTheDocument();
    expect(alerts()).toEqual(['Bluetooth pairing: "up" and "down" are not on this pedal.']);
    expect(saveButton()).toBeDisabled();
    await choose("Bluetooth pairing", "B", "C");
    expect(alerts()).toEqual([]);
    const saved = await save();
    expect(saved.shortcuts).toMatchObject({ bluetooth_pairing: ["B", "C"], wifi_toggle: ["1", "A"] });
  });
});

describe("shortcut helpers", () => {
  it("read a pair only when it has exactly two names", () => {
    expect(readPair(["A", "B"])).toEqual(["A", "B"]);
    expect(readPair(["A", "A"])).toEqual(["A", "A"]);
    for (const value of [[], ["A"], ["A", "B", "C"], ["A", ""], ["A", 2], "A,B", null, undefined, {}]) {
      expect(readPair(value)).toEqual([]);
    }
  });

  it("keep unknown keys in place and backfill the rest", () => {
    expect(Object.keys(withShortcutDefaults({ wifi_toggle: ["A", "B"], extra: 1 })))
      .toEqual(["wifi_toggle", "extra", "hold_seconds", "bluetooth_pairing"]);
    expect(withShortcutDefaults(["not", "an", "object"])).toEqual({ hold_seconds: 2, bluetooth_pairing: [], wifi_toggle: [] });
    expect(withShortcutDefaults({ hold_seconds: 10 }).hold_seconds).toBe(10);
    expect(withShortcutDefaults({ hold_seconds: 1.5 }).hold_seconds).toBe(2);
  });

  it("report every problem at once", () => {
    expect(shortcutProblems({ hold_seconds: null, bluetooth_pairing: ["A", ""], wifi_toggle: ["B", "B"] }, CAPTAIN_10.switches))
      .toEqual([
        "Enter a hold time from 1 to 10 whole seconds.",
        "Bluetooth pairing: choose two switches, or set both to Off.",
        "Wi-Fi on/off: choose two different switches.",
      ]);
    expect(shortcutProblems({ hold_seconds: 2, bluetooth_pairing: [], wifi_toggle: [] }, CAPTAIN_10.switches)).toEqual([]);
  });
});
