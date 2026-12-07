import { describe, expect, it } from "vitest";
import type { Manifest, PluginManifestEntry } from "./protocol";
import { blankPatch, newPatchAt, profileChannel, rigSelect, rigSelectMessage } from "./new-patch";

const channel = { type: "int" as const, min: 1, max: 16, default: 1, label: "Channel" };

function kemper(label: string, banks: number): PluginManifestEntry {
  return {
    label, version: "1", config_schema: { key: "kemper", label, fields: {} },
    messages: {
      kemper_morph: { label: "Morph", params: { value: { type: "int", min: 0, max: 127, default: 64 }, channel } },
      kemper_rig: {
        label: "Select Rig",
        params: {
          bank: { type: "int", min: 1, max: banks, default: 1 },
          rig: { type: "int", min: 1, max: 5, default: 1 },
          channel,
        },
      },
    },
  };
}

function profiler(): PluginManifestEntry {
  const plugin = kemper("PROFILER", 125);
  plugin.config_schema!.fields = {
    mode: { type: "enum", values: ["performance", "browse"], default: "performance" },
  };
  plugin.messages.kemper_rig.requires = { mode: "performance" };
  plugin.messages.kemper_browse_rig = {
    label: "Select Browse MIDI Program",
    params: { program: { type: "int", min: 0, max: 127, default: 0 }, channel },
    requires: { mode: "browse" },
  };
  return plugin;
}

const manifest: Manifest = {
  core_messages: { pc: { label: "Program Change", params: { program: { type: "int", min: 0, max: 127 }, channel } } },
  plugins: {
    kemper_player: kemper("Kemper Player", 25),
    kemper_head: profiler(),
    generic_midi: { label: "Generic MIDI", version: "1", messages: {} },
  },
};

describe("the rig select of a profile", () => {
  it("is the Kemper Player's Select Rig, with its 25 banks of 5", () => {
    expect(rigSelect(manifest, "kemper_player", {})).toMatchObject({ type: "kemper_rig", maxBank: 25, maxRig: 5 });
  });

  it("is the PROFILER's Performance slot in Performance mode, and when no mode is stored", () => {
    expect(rigSelect(manifest, "kemper_head", { kemper: { mode: "performance" } }))
      .toMatchObject({ type: "kemper_rig", maxBank: 125 });
    expect(rigSelect(manifest, "kemper_head", {})).toMatchObject({ type: "kemper_rig", maxBank: 125 });
  });

  it("is absent for a PROFILER in Browse mode, whose programs are assigned on the Kemper", () => {
    expect(rigSelect(manifest, "kemper_head", { kemper: { mode: "browse" } })).toBeNull();
  });

  it.each(["generic_midi", "other", ""])("is absent for the profile kind '%s'", kind => {
    expect(rigSelect(manifest, kind, {})).toBeNull();
  });

  it("is absent before the manifest arrived", () => {
    expect(rigSelect(null, "kemper_player", {})).toBeNull();
  });
});

describe("the message that loads the rig of a place", () => {
  const select = rigSelect(manifest, "kemper_player", {});

  it("addresses the bank and the rig of the place", () => {
    expect(rigSelectMessage(select, {}, 3, 4)).toEqual({ type: "kemper_rig", bank: 3, rig: 4, channel: 1 });
  });

  it("is sent on the profile's MIDI channel", () => {
    expect(rigSelectMessage(select, { midi_channel: 7 }, 1, 1)).toMatchObject({ channel: 7 });
  });

  it.each([0, 17, 2.5, "3", null])("falls back to channel 1 for the stored channel %s", stored => {
    expect(profileChannel({ midi_channel: stored })).toBe(1);
  });

  it.each([[26, 1], [0, 1], [1, 6], [1, 0], [1.5, 1]])("is absent for the place %s/%s, which the Kemper does not have", (bank, slot) => {
    expect(rigSelectMessage(select, {}, bank, slot)).toBeNull();
  });

  it("is absent without a rig select", () => {
    expect(rigSelectMessage(null, {}, 1, 1)).toBeNull();
  });
});

describe("a new patch", () => {
  it("leaves every switch unbound, free for the Preset navigation row", () => {
    expect(blankPatch("New patch").bindings).toEqual([]);
  });

  it("loads the rig of its own place on a Kemper profile", () => {
    expect(newPatchAt("Lead", 2, 5, manifest, "kemper_player", { midi_channel: 2 })).toEqual({
      name: "Lead",
      tft_color: "#00ff88",
      on_enter: { messages: [{ type: "kemper_rig", bank: 2, rig: 5, channel: 2 }] },
      bindings: [],
    });
  });

  it("sends nothing on enter where the profile cannot select a rig", () => {
    for (const patch of [
      newPatchAt("Preset", 1, 1, manifest, "generic_midi", {}),
      newPatchAt("Browse", 1, 1, manifest, "kemper_head", { kemper: { mode: "browse" } }),
      newPatchAt("Slot 6", 1, 6, manifest, "kemper_player", {}),
      newPatchAt("Early", 1, 1, null, "kemper_player", {}),
    ]) {
      expect(patch.on_enter).toBeUndefined();
      expect(patch.bindings).toEqual([]);
    }
  });
});
