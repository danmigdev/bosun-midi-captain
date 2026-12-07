import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import StarterLayout from "../../src/components/StarterLayout.svelte";
import { CAPTAIN_10, MINI_6 } from "../../src/lib/hardware";
import type { Manifest, Patch } from "../../src/lib/protocol";

// A pedal that holds its own patches: the dialog asks it which places are
// taken, and writes to it. `sent` logs the writes and the reads of one patch;
// `lists` counts how often the list was asked for.
const pedal = vi.hoisted(() => {
  const sent: string[] = [];
  const patches: Record<string, unknown> = {};
  const state = { failAfter: Infinity, gate: null as Promise<void> | null, lists: 0, listFails: 0, listGate: null as Promise<void> | null };
  return {
    sent, patches, state,
    send: vi.fn(async (message: { type: string; bank?: number; slot?: number; patch?: unknown }) => {
      if (message.type === "LIST_PATCHES") {
        state.lists += 1;
        if (state.listGate) await state.listGate;
        if (state.listFails > 0) { state.listFails -= 1; throw new Error("timeout: LIST_PATCHES#3"); }
        return { type: "PATCH_LIST", patches: Object.keys(patches).map(id => {
          const [bank, slot] = id.split("/").map(Number);
          return { bank, slot, name: (patches[id] as { name?: string }).name ?? "", dirty: false };
        }) };
      }
      if (state.gate) await state.gate;
      if (sent.length >= state.failAfter) throw new Error("error: storage_full");
      sent.push(`${message.type} ${message.bank}/${message.slot}`);
      if (message.type === "PUT_PATCH") patches[`${message.bank}/${message.slot}`] = message.patch;
      if (message.type === "GET_PATCH") return { type: "PATCH", patch: patches[`${message.bank}/${message.slot}`] };
      return { type: message.type === "SAVE_NOW" ? "SAVED" : "ACK" };
    }),
    cmd: { putGlobal: vi.fn(async (_device: Record<string, unknown>) => ({ type: "ACK" })) },
  };
});
vi.mock("../../src/lib/protocol", async (original) => ({
  ...await original<typeof import("../../src/lib/protocol")>(), cmd: pedal.cmd, sendAndAwait: pedal.send,
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  pedal.sent.length = 0;
  for (const key of Object.keys(pedal.patches)) delete pedal.patches[key];
  Object.assign(pedal.state, { failAfter: Infinity, gate: null, lists: 0, listFails: 0, listGate: null });
});

const channel = { type: "int" as const, min: 1, max: 16, default: 1 };
const manifest: Manifest = {
  core_messages: {},
  plugins: {
    kemper_player: {
      label: "Kemper Player", version: "1",
      messages: {
        kemper_rig: { label: "Select Rig", params: {
          bank: { type: "int", min: 1, max: 25, default: 1 }, rig: { type: "int", min: 1, max: 5, default: 1 }, channel } },
        kemper_effect_toggle: { label: "Effect Slot On/Off", params: {
          slot: { type: "enum", values: ["A", "B", "C", "D"], default: "A" },
          value: { type: "enum", values: ["on", "off"], default: "on" }, channel } },
        kemper_tuner: { label: "Tuner", params: { state: { type: "enum", values: ["on", "off"], default: "on" }, channel } },
      },
    },
    generic_midi: { label: "Generic MIDI", version: "1", messages: {} },
  },
};

const mine = (name = "MINE"): Patch => ({ name, bindings: [{ switch: "A", mode: "tap", label: "", actions: { press: { messages: [] } } }] });

/** Open the dialog on a pedal that has these patches, and wait until it has read them. */
async function open(props: Record<string, unknown> = {}, stored: Record<string, Patch> = {}) {
  Object.assign(pedal.patches, stored);
  const onWritten = vi.fn(), onClose = vi.fn();
  const view = render(StarterLayout, {
    manifest, activeKind: "kemper_player", device: {}, hardware: CAPTAIN_10, onWritten, onClose, ...props,
  });
  if (props.activeKind === undefined) await screen.findByText(/Creates|has a patch already/);
  return { view, onWritten, onClose };
}
const banks = () => screen.getByLabelText(/Banks you use/) as HTMLInputElement;
const create = () => screen.getByRole("button", { name: "Create layout" });
const role = (sw: string) => screen.getByLabelText(`Switch ${sw}`) as HTMLSelectElement;

describe("StarterLayout", () => {
  it("offers five banks and the suggested switches of the 10-switch Captain", async () => {
    await open();
    expect(banks()).toHaveValue(5);
    expect(banks()).toHaveAttribute("max", "25");
    expect(["1", "2", "3", "4", "up", "A", "B", "C", "D", "down"].map(sw => role(sw).value)).toEqual(
      ["fx:A", "fx:B", "fx:C", "fx:D", "bank_both", "rig:1", "rig:2", "rig:3", "rig:4", "rig:5"]);
    expect(screen.getByText(/Creates 25 patches: 5 banks of 5 rigs\./)).toBeInTheDocument();
    expect(create()).toBeEnabled();
  });

  it("offers the Mini 6 its six switches", async () => {
    await open({ hardware: MINI_6 });
    expect(screen.getAllByRole("combobox")).toHaveLength(6);
    expect(["A", "B", "C", "1", "2", "3"].map(sw => role(sw).value)).toEqual(
      ["rig:1", "rig:2", "rig:3", "rig:4", "rig:5", "bank_both"]);
  });

  it("follows the number of banks, and refuses one the Kemper does not have", async () => {
    await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    expect(screen.getByText(/Creates 5 patches: 1 bank of 5 rigs\./)).toBeInTheDocument();
    for (const value of ["0", "26", "2.5", ""]) {
      await fireEvent.input(banks(), { target: { value } });
      expect(screen.getByRole("alert")).toHaveTextContent("Enter a whole number of banks from 1 to 25.");
      expect(create()).toBeDisabled();
    }
    await fireEvent.click(create());
    expect(pedal.sent).toEqual([]);
  });

  it("starts from the banks the profile already has, unless the player typed a number", async () => {
    await open({}, { "8/1": mine("Far"), "40/1": mine("Beyond") });
    expect(banks()).toHaveValue(8);
  });

  it("keeps a number the player typed while the pedal's list was on its way", async () => {
    let release!: () => void;
    pedal.state.listGate = new Promise<void>(resolve => { release = resolve; });
    Object.assign(pedal.patches, { "8/1": mine("Far") });
    render(StarterLayout, { manifest, activeKind: "kemper_player", device: {}, hardware: CAPTAIN_10, onClose: vi.fn() });
    await fireEvent.input(banks(), { target: { value: "2" } });
    release();
    await screen.findByText(/Creates 10 patches/);
    expect(banks()).toHaveValue(2);
  });

  it("says which rigs no switch loads and when no switch changes bank", async () => {
    await open();
    expect(screen.queryByText(/No switch loads rig/)).toBeNull();
    expect(screen.queryByText(/No switch changes bank/)).toBeNull();
    expect(screen.getByText(/a press goes to the next bank, a long hold to the one before/)).toBeInTheDocument();
    await fireEvent.change(role("D"), { target: { value: "tuner" } });
    await fireEvent.change(role("down"), { target: { value: "" } });
    await fireEvent.change(role("up"), { target: { value: "fx:A" } });
    expect(screen.getByText(/No switch loads rig 4, 5\./)).toBeInTheDocument();
    expect(screen.getByText(/No switch changes bank\./)).toBeInTheDocument();
    expect(screen.queryByText(/a long hold to the one before/)).toBeNull();
    await fireEvent.click(screen.getByRole("button", { name: "Suggested layout" }));
    expect(role("D")).toHaveValue("rig:4");
    expect(screen.queryByText(/No switch loads rig/)).toBeNull();
  });

  it("says when the bank steps of Settings stop before the banks it writes", async () => {
    await open({ device: { bank_count: 3 } });
    expect(screen.getByText(/limits bank steps to 3 banks/)).toBeInTheDocument();
  });

  it("writes the navigation row, then every patch, and reports the run", async () => {
    const { onWritten, onClose } = await open({ device: { midi_channel: 6 } });
    await fireEvent.input(banks(), { target: { value: "2" } });
    await fireEvent.change(role("4"), { target: { value: "tuner" } });
    await fireEvent.click(create());
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
    expect(pedal.cmd.putGlobal).toHaveBeenCalledExactlyOnceWith({
      midi_channel: 6, preset_navigation: { switches: { A: 1, B: 2, C: 3, D: 4, down: 5 } },
    });
    expect(pedal.sent).toHaveLength(20);
    expect(pedal.sent.slice(0, 4)).toEqual(["PUT_PATCH 1/1", "SAVE_NOW 1/1", "PUT_PATCH 1/2", "SAVE_NOW 1/2"]);
    expect(pedal.sent[pedal.sent.length - 1]).toBe("SAVE_NOW 2/5");
    const last = pedal.patches["2/5"] as Patch;
    expect(last).toMatchObject({ name: "Rig 2-5", on_enter: { messages: [{ type: "kemper_rig", bank: 2, rig: 5, channel: 6 }] } });
    expect(last.bindings.map(binding => [binding.switch, binding.label])).toEqual(
      [["1", "FX A"], ["2", "FX B"], ["3", "FX C"], ["4", "Tuner"], ["up", "Bank"]]);
    expect(onWritten).toHaveBeenCalledExactlyOnceWith({ created: 10, updated: 0, complete: true, wasEmpty: true });
  });

  it("remembers the chosen switches for the next time", async () => {
    const first = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    await fireEvent.change(role("4"), { target: { value: "tuner" } });
    await fireEvent.click(create());
    await waitFor(() => expect(first.onClose).toHaveBeenCalled());
    first.view.unmount();
    await open();
    expect(role("4")).toHaveValue("tuner");
  });

  it("keeps existing patches, and gives them the switches only when asked", async () => {
    const { onWritten } = await open({}, { "1/2": mine() });
    await fireEvent.input(banks(), { target: { value: "1" } });
    expect(screen.getByText(/Creates 4 patches\.\s+1 patch of this bank\s+exists already and\s+is kept as it is\./)).toBeInTheDocument();
    await fireEvent.click(screen.getByRole("checkbox"));
    await fireEvent.click(create());
    await waitFor(() => expect(onWritten).toHaveBeenCalled());
    expect(pedal.sent.slice(-3)).toEqual(["GET_PATCH 1/2", "PUT_PATCH 1/2", "SAVE_NOW 1/2"]);
    expect(pedal.patches["1/2"]).toMatchObject({ name: "MINE", on_enter: { messages: [{ bank: 1, rig: 2 }] } });
    expect(onWritten).toHaveBeenCalledWith({ created: 4, updated: 1, complete: true, wasEmpty: false });
  });

  it("disables the run when there is nothing to write", async () => {
    const full = Object.fromEntries([1, 2, 3, 4, 5].map(slot => [`1/${slot}`, mine(`Rig 1-${slot}`)]));
    await open({ device: { preset_navigation: { switches: { A: 1, B: 2, C: 3, D: 4, down: 5 } } } }, full);
    await fireEvent.input(banks(), { target: { value: "1" } });
    expect(screen.getByText(/Every rig of this bank has a patch already\./)).toBeInTheDocument();
    expect(screen.getByText(/Nothing to write/)).toBeInTheDocument();
    expect(create()).toBeDisabled();
    await fireEvent.click(screen.getByRole("checkbox"));
    expect(create()).toBeEnabled();
  });

  it("says how far a failed run came, stays open, and shows what is left to do", async () => {
    pedal.state.failAfter = 5;
    const { onWritten, onClose } = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    await fireEvent.click(create());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Stopped after 2 of 5 patches: error: storage_full. The patches written so far are saved. " +
      "Check the connection and run the starter layout again: it continues where it stopped.");
    expect(onWritten).toHaveBeenCalledExactlyOnceWith({ created: 2, updated: 0, complete: false, wasEmpty: true });
    expect(onClose).not.toHaveBeenCalled();
    // The pedal now has 1/1, 1/2 and the third, written but not saved: the list is read again.
    expect(await screen.findByText(/Creates 2 patches\.\s+3 patches of this bank\s+exist already/)).toBeInTheDocument();
    expect(create()).toBeEnabled();
  });

  it("writes a slow command once more before giving up", async () => {
    const { onWritten } = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    const before = pedal.send.mock.calls.length;
    pedal.send.mockImplementationOnce(async (message: { type: string }) => {
      if (message.type === "LIST_PATCHES") return { type: "PATCH_LIST", patches: [] };
      throw new Error("timeout: PUT_PATCH#7");
    });
    pedal.send.mockRejectedValueOnce(new Error("timeout: PUT_PATCH#7"));
    await fireEvent.click(create());
    await waitFor(() => expect(onWritten).toHaveBeenCalledWith(expect.objectContaining({ created: 5, complete: true })));
    // One read of the list, ten writes, and the one that was sent a second time.
    expect(pedal.send.mock.calls.length - before).toBe(12);
  });

  it("cannot be closed or changed while it writes", async () => {
    const { onClose, onWritten } = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    let release!: () => void;
    pedal.state.gate = new Promise<void>(resolve => { release = resolve; });
    await fireEvent.click(create());
    expect(await screen.findByText("Writing 0 of 5…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Writing…" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    expect(banks()).toBeDisabled();
    expect(role("A")).toBeDisabled();
    await fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText(/Creates 5 patches: 1 bank of 5 rigs\./)).toBeInTheDocument();
    release();
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
    expect(onWritten).toHaveBeenCalledWith({ created: 5, updated: 0, complete: true, wasEmpty: true });
  });

  it("closes on Cancel and on Escape without writing", async () => {
    const { onClose } = await open();
    await fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    await fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(2);
    expect(pedal.sent).toEqual([]);
    expect(pedal.cmd.putGlobal).not.toHaveBeenCalled();
  });

  it("explains itself on a profile that cannot select a rig", async () => {
    await open({ activeKind: "generic_midi" });
    expect(screen.getByRole("dialog")).toHaveTextContent("needs a profile that selects rigs by bank and number");
    expect(screen.queryByRole("button", { name: "Create layout" })).toBeNull();
  });
});

describe("StarterLayout and the patches that are on the pedal", () => {
  it("offers nothing to write until it has read the pedal's patches", async () => {
    let release!: () => void;
    pedal.state.listGate = new Promise<void>(resolve => { release = resolve; });
    Object.assign(pedal.patches, { "1/1": mine(), "1/2": mine(), "1/3": mine(), "1/4": mine(), "1/5": mine() });
    render(StarterLayout, { manifest, activeKind: "kemper_player", device: {}, hardware: CAPTAIN_10, onClose: vi.fn() });
    expect(screen.getByRole("status")).toHaveTextContent("Reading the pedal's patches…");
    expect(screen.queryByText(/Creates/)).toBeNull();
    expect(create()).toBeDisabled();
    await fireEvent.click(create());
    expect(pedal.sent).toEqual([]);
    release();
    expect(await screen.findByText(/Creates 20 patches\.\s+5 patches of these banks\s+exist already/)).toBeInTheDocument();
    expect(create()).toBeEnabled();
  });

  it("reads the list again when the run starts, and never writes over a patch that came in meanwhile", async () => {
    const { onWritten } = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    expect(screen.getByText(/Creates 5 patches: 1 bank of 5 rigs\./)).toBeInTheDocument();
    // Another editor, or the pedal's list arriving late: 1/3 is there now.
    const theirs = mine("THEIRS");
    pedal.patches["1/3"] = theirs;
    await fireEvent.click(create());
    await waitFor(() => expect(onWritten).toHaveBeenCalled());
    expect(pedal.patches["1/3"]).toBe(theirs);
    expect(pedal.sent).not.toContain("PUT_PATCH 1/3");
    expect(pedal.sent.filter(line => line.startsWith("PUT_PATCH"))).toHaveLength(4);
    expect(onWritten).toHaveBeenCalledWith({ created: 4, updated: 0, complete: true, wasEmpty: false });
    expect(pedal.state.lists).toBe(2);
  });

  it("writes nothing when the list cannot be read at the start of a run", async () => {
    const { onWritten, onClose } = await open();
    await fireEvent.input(banks(), { target: { value: "1" } });
    pedal.state.listFails = 1;
    await fireEvent.click(create());
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The pedal's patches could not be read: timeout: LIST_PATCHES#3. Nothing was written. Check the connection and try again.");
    expect(pedal.sent).toEqual([]);
    expect(pedal.cmd.putGlobal).not.toHaveBeenCalled();
    expect(onWritten).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("says so when the list cannot be read on opening, and reads it again on request", async () => {
    pedal.state.listFails = 1;
    render(StarterLayout, { manifest, activeKind: "kemper_player", device: {}, hardware: CAPTAIN_10, onClose: vi.fn() });
    expect(await screen.findByRole("alert")).toHaveTextContent("The pedal's patches could not be read: timeout: LIST_PATCHES#3.");
    expect(create()).toBeDisabled();
    await fireEvent.click(screen.getByRole("button", { name: "Read again" }));
    expect(await screen.findByText(/Creates 25 patches/)).toBeInTheDocument();
    expect(create()).toBeEnabled();
  });

  it("stays open and says there is nothing to write when the fresh list has every patch", async () => {
    const { onWritten, onClose } = await open({ device: { preset_navigation: { switches: { A: 1, B: 2, C: 3, D: 4, down: 5 } } } });
    await fireEvent.input(banks(), { target: { value: "1" } });
    for (const slot of [1, 2, 3, 4, 5]) pedal.patches[`1/${slot}`] = mine(`Rig 1-${slot}`);
    await fireEvent.click(create());
    expect(await screen.findByText(/Nothing to write/)).toBeInTheDocument();
    expect(pedal.sent).toEqual([]);
    expect(onWritten).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
  });
});
