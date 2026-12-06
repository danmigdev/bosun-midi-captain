import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render } from "@testing-library/svelte";
import PatchEditor from "../../src/components/PatchEditor.svelte";
import { fallbackManifest, type Patch } from "../../src/lib/protocol";
import { reactiveFixture } from "../reactive-fixture.svelte";

const commands = vi.hoisted(() => ({
  putBinding: vi.fn(), putPatch: vi.fn(), getPatch: vi.fn(async () => ({})), getStats: vi.fn(),
  listPatches: vi.fn(async () => {}),
}));
vi.mock("../../src/lib/protocol", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../src/lib/protocol")>(), cmd: commands,
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

function swatch(container: HTMLElement, color: string): HTMLButtonElement {
  return container.querySelector<HTMLButtonElement>(`.patchcolor button.swatch[aria-label="${color}"]`)!;
}

describe("patch screen color", () => {
  // App seeds the editor with { name, bindings: [] } for the moment before the
  // pedal's PATCH arrives: that placeholder has no tft_color.
  it("shows a patch that has no color of its own without giving it one", async () => {
    const placeholder = reactiveFixture<Patch>({ name: "CLEAN", bindings: [] });
    const view = render(PatchEditor, { bank: 1, slot: 2, patch: placeholder, manifest: fallbackManifest() });
    expect(swatch(view.container, "#ffffff")).toHaveAttribute("aria-pressed", "true");
    expect(placeholder.tft_color).toBeUndefined();
    expect(commands.putPatch).not.toHaveBeenCalled();
  });

  it("writes the color that is picked", async () => {
    const view = render(PatchEditor, {
      bank: 1, slot: 2, patch: reactiveFixture<Patch>({ name: "CLEAN", bindings: [] }), manifest: fallbackManifest(),
    });
    await fireEvent.click(swatch(view.container, "#ff0000"));
    expect(commands.putPatch).toHaveBeenCalledTimes(1);
    expect(commands.putPatch).toHaveBeenCalledWith(1, 2, expect.objectContaining({ name: "CLEAN", tft_color: "#ff0000" }));
    expect(swatch(view.container, "#ff0000")).toHaveAttribute("aria-pressed", "true");
    expect(swatch(view.container, "#ffffff")).toHaveAttribute("aria-pressed", "false");
  });

  it("keeps showing and changing a color the patch already has", async () => {
    const view = render(PatchEditor, {
      bank: 3, slot: 1, patch: reactiveFixture<Patch>({ name: "JAZZ", tft_color: "#00ff00", bindings: [] }), manifest: fallbackManifest(),
    });
    expect(swatch(view.container, "#00ff00")).toHaveAttribute("aria-pressed", "true");
    await fireEvent.click(swatch(view.container, "#0000ff"));
    expect(commands.putPatch).toHaveBeenCalledWith(3, 1, expect.objectContaining({ tft_color: "#0000ff" }));
  });
});
