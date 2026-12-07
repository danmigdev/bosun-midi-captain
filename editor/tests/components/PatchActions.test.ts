import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import PatchActions from "../../src/components/PatchActions.svelte";

const mock = vi.hoisted(() => {
  const calls: string[] = [];
  const record = (name: string) => vi.fn(async (...args: unknown[]) => { calls.push([name, ...args].join(" ")); });
  return {
    calls,
    cmd: {
      discard: record("discard"), deletePatch: record("deletePatch"),
      listPatches: record("listPatches"), switchPatch: record("switchPatch"), putPatch: record("putPatch"),
    },
  };
});
vi.mock("../../src/lib/protocol", async (original) => ({
  ...await original<typeof import("../../src/lib/protocol")>(), cmd: mock.cmd,
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
beforeEach(() => { vi.clearAllMocks(); mock.calls.length = 0; });

// Two other patches carry unsaved edits that a delete must leave alone.
const patches = [
  { bank: 1, slot: 1, name: "Clean", dirty: false },
  { bank: 2, slot: 3, name: "Lead", dirty: true },
  { bank: 4, slot: 2, name: "Ambient", dirty: true },
];
const current = { bank: 2, slot: 3, patch: { name: "Lead" } };

describe("PatchActions delete", () => {
  it("discards only the deleted patch's unsaved edits, then deletes it", async () => {
    render(PatchActions, { patches, currentPatchEnvelope: current });
    await fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    await fireEvent.click(screen.getByRole("button", { name: "Delete", exact: true }));
    await waitFor(() => expect(mock.cmd.switchPatch).toHaveBeenCalled());
    expect(mock.calls).toEqual(["discard 2 3", "deletePatch 2 3", "listPatches", "switchPatch 1 1"]);
  });

  it("explains that the deletion includes the patch's unsaved edits", async () => {
    render(PatchActions, { patches, currentPatchEnvelope: current });
    await fireEvent.click(screen.getByRole("button", { name: "Delete…" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("including its unsaved edits");
  });
});

describe("PatchActions new patch", () => {
  const channel = { type: "int" as const, min: 1, max: 16, default: 1 };
  const manifest = {
    core_messages: {},
    plugins: { kemper_player: { label: "Kemper Player", version: "1", messages: { kemper_rig: {
      label: "Select Rig",
      params: { bank: { type: "int" as const, min: 1, max: 25, default: 1 }, rig: { type: "int" as const, min: 1, max: 5, default: 1 }, channel },
    } } } },
  };

  async function createAt(props: Record<string, unknown>, bank: string, slot: string) {
    render(PatchActions, { patches, currentPatchEnvelope: null, ...props });
    await fireEvent.click(screen.getByRole("button", { name: "+ New patch" }));
    await fireEvent.input(screen.getByLabelText("Bank"), { target: { value: bank } });
    await fireEvent.input(screen.getByLabelText("Slot"), { target: { value: slot } });
    await fireEvent.click(screen.getByRole("button", { name: "Create", exact: true }));
    await waitFor(() => expect(mock.cmd.switchPatch).toHaveBeenCalled());
    return mock.cmd.putPatch.mock.calls[0] as unknown[];
  }

  it("loads the rig of the place it is made at, on the profile's channel, with its switches unbound", async () => {
    const [bank, slot, patch] = await createAt({ manifest, activeKind: "kemper_player", device: { midi_channel: 4 } }, "3", "2");
    expect([bank, slot]).toEqual([3, 2]);
    expect(patch).toEqual({
      name: "New patch", tft_color: "#00ff88",
      on_enter: { messages: [{ type: "kemper_rig", bank: 3, rig: 2, channel: 4 }] },
      bindings: [],
    });
  });

  it("sends nothing on enter on a profile that cannot select a rig", async () => {
    const [, , patch] = await createAt({ manifest, activeKind: "generic_midi", device: {} }, "3", "2");
    expect(patch).toEqual({ name: "New patch", tft_color: "#00ff88", bindings: [] });
  });
});
