import { beforeEach, describe, expect, it } from "vitest";
import type { Manifest, Patch, PluginManifestEntry } from "./protocol";
import { CAPTAIN_10, MINI_6 } from "./hardware";
import {
  ROLE_BANK_BOTH, ROLE_NONE, ROLE_TUNER, StarterLayoutError, applyStarterLayout, defaultChoice, loadChoice,
  navigationSwitches, resolveChoice, saveChoice, starterBanks, starterBindings, starterKit, starterPlan,
  withStarterSwitches, type StarterKit, type StarterMessage,
} from "./starter-layout";

const channel = { type: "int" as const, min: 1, max: 16, default: 1, label: "Channel" };

function player(): PluginManifestEntry {
  return {
    label: "Kemper Player", version: "1", config_schema: { key: "kemper", label: "Kemper", fields: {} },
    messages: {
      kemper_rig: {
        label: "Select Rig",
        params: { bank: { type: "int", min: 1, max: 25, default: 1 }, rig: { type: "int", min: 1, max: 5, default: 1 }, channel },
      },
      kemper_effect_toggle: {
        label: "Effect Slot On/Off",
        params: {
          slot: { type: "enum", values: ["A", "B", "C", "D", "X", "Mod", "Delay", "Reverb"], default: "A" },
          value: { type: "enum", values: ["on", "off"], default: "on" },
          channel,
        },
      },
      kemper_tuner: { label: "Tuner", params: { state: { type: "enum", values: ["on", "off"], default: "on" }, channel } },
      kemper_tap_tempo: { label: "Tap Tempo", params: { channel } },
    },
  };
}

const manifest: Manifest = {
  core_messages: { captain_bank_step: { label: "Step Captain Bank", params: { delta: { type: "int", min: -10, max: 10, default: 1 } } } },
  plugins: { kemper_player: player(), generic_midi: { label: "Generic MIDI", version: "1", messages: {} } },
};

function kit(device: Record<string, unknown> = {}): StarterKit {
  return starterKit(manifest, "kemper_player", device)!;
}

beforeEach(() => localStorage.clear());

describe("where the starter layout is offered", () => {
  it("is offered for a profile that selects rigs by bank and number", () => {
    expect(kit()).toMatchObject({ rigs: 5, channel: 1, effectType: "kemper_effect_toggle" });
    expect(kit().select).toMatchObject({ type: "kemper_rig", maxBank: 25 });
  });

  it.each(["generic_midi", "other", ""])("is not offered for the profile kind '%s'", kind => {
    expect(starterKit(manifest, kind, {})).toBeNull();
  });

  it("is not offered before the manifest arrived", () => {
    expect(starterKit(null, "kemper_player", {})).toBeNull();
  });

  it("offers the rigs, the effect slots, the bank steps, the tuner and tap tempo", () => {
    expect(kit().roles.map(role => role.id)).toEqual([
      "", "rig:1", "rig:2", "rig:3", "rig:4", "rig:5",
      "fx:A", "fx:B", "fx:C", "fx:D", "fx:X", "fx:Mod", "fx:Delay", "fx:Reverb",
      "bank_both", "bank_up", "bank_down", "tuner", "tap",
    ]);
  });

  it("offers no effect, tuner or tap role to a profile without those messages", () => {
    const bare: Manifest = { core_messages: {}, plugins: { kemper_player: {
      ...player(), messages: { kemper_rig: player().messages.kemper_rig },
    } } };
    const bareKit = starterKit(bare, "kemper_player", {})!;
    expect(bareKit.roles.map(role => role.id)).toEqual([
      "", "rig:1", "rig:2", "rig:3", "rig:4", "rig:5", "bank_both", "bank_up", "bank_down",
    ]);
    expect(bareKit.effectType).toBeUndefined();
    expect(defaultChoice(bareKit, CAPTAIN_10)).toMatchObject({ "1": "", "4": "", up: "bank_both", A: "rig:1" });
  });
});

describe("the layout offered at first", () => {
  it("puts the rigs on the bottom row, the effects on top and the bank on the last switch", () => {
    expect(defaultChoice(kit(), CAPTAIN_10)).toEqual({
      "1": "fx:A", "2": "fx:B", "3": "fx:C", "4": "fx:D", up: "bank_both",
      A: "rig:1", B: "rig:2", C: "rig:3", D: "rig:4", down: "rig:5",
    });
  });

  it("gives the Mini 6 all five rigs and the bank switch", () => {
    expect(defaultChoice(kit(), MINI_6)).toEqual({
      A: "rig:1", B: "rig:2", C: "rig:3", "1": "rig:4", "2": "rig:5", "3": "bank_both",
    });
  });

  it("remembers the last choice per pedal model", () => {
    const choice = { ...defaultChoice(kit(), CAPTAIN_10), "4": ROLE_TUNER };
    saveChoice(CAPTAIN_10, choice);
    expect(loadChoice(kit(), CAPTAIN_10)).toEqual(choice);
    expect(loadChoice(kit(), MINI_6)).toEqual(defaultChoice(kit(), MINI_6));
  });

  it("repairs a stored choice: unknown roles and missing switches fall back, foreign switches go", () => {
    const repaired = resolveChoice(kit(), CAPTAIN_10, { "1": "fx:Nope", "2": ROLE_NONE, A: 7, ghost: "tuner" });
    expect(repaired).toEqual({ ...defaultChoice(kit(), CAPTAIN_10), "2": ROLE_NONE });
    expect(resolveChoice(kit(), CAPTAIN_10, "broken")).toEqual(defaultChoice(kit(), CAPTAIN_10));
  });

  it("survives unreadable storage", () => {
    localStorage.setItem("BOSUN_STARTER_LAYOUT", "{not json");
    expect(loadChoice(kit(), CAPTAIN_10)).toEqual(defaultChoice(kit(), CAPTAIN_10));
  });
});

describe("what the layout writes into a patch", () => {
  const bindings = starterBindings(kit({ midi_channel: 3 }), CAPTAIN_10, {
    ...defaultChoice(kit(), CAPTAIN_10), "3": ROLE_TUNER, "4": "tap", B: "bank_up", C: "bank_down", D: ROLE_NONE,
  });
  const of = (sw: string) => bindings.find(binding => binding.switch === sw);

  it("leaves rig switches and unused switches unbound", () => {
    expect(bindings.map(binding => binding.switch)).toEqual(["1", "2", "3", "4", "up", "B", "C"]);
  });

  it("turns an effect slot on and off with a latched switch, on the profile's channel", () => {
    expect(of("1")).toEqual({
      switch: "1", mode: "latched", label: "FX A", led: { on: "#3a8eff" },
      actions: {
        toggle_on: { messages: [{ type: "kemper_effect_toggle", slot: "A", value: "on", channel: 3 }] },
        toggle_off: { messages: [{ type: "kemper_effect_toggle", slot: "A", value: "off", channel: 3 }] },
      },
    });
  });

  it("names a slot that has a word by that word", () => {
    const delay = starterBindings(kit(), CAPTAIN_10, { ...defaultChoice(kit(), CAPTAIN_10), "1": "fx:Delay" })[0];
    expect(delay).toMatchObject({ label: "Delay", actions: { toggle_on: { messages: [{ slot: "Delay", value: "on" }] } } });
  });

  it("steps the bank up on a press and down on a long press", () => {
    expect(of("up")).toMatchObject({
      mode: "long_press_alt",
      actions: {
        press: { messages: [{ type: "captain_bank_step", delta: 1 }] },
        long_press: { messages: [{ type: "captain_bank_step", delta: -1 }] },
      },
    });
    expect(of("B")).toMatchObject({ mode: "tap", actions: { press: { messages: [{ type: "captain_bank_step", delta: 1 }] } } });
    expect(of("C")).toMatchObject({ mode: "tap", actions: { press: { messages: [{ type: "captain_bank_step", delta: -1 }] } } });
  });

  it("uses the Quick setup recipes for the tuner and tap tempo, on the profile's channel", () => {
    expect(of("3")).toMatchObject({
      mode: "latched", label: "Tuner",
      actions: {
        toggle_on: { messages: [{ type: "kemper_tuner", state: "on", channel: 3 }] },
        toggle_off: { messages: [{ type: "kemper_tuner", state: "off", channel: 3 }] },
      },
    });
    expect(of("4")).toMatchObject({ mode: "tap", actions: { press: { messages: [{ type: "kemper_tap_tempo", channel: 3 }] } } });
  });

  it("gives every binding a light", () => {
    for (const binding of bindings) expect(binding.led?.on).toMatch(/^#[0-9a-f]{6}$/);
  });
});

describe("the plan of a run", () => {
  const choice = defaultChoice(kit(), CAPTAIN_10);

  it("writes a patch for every rig of the banks, each loading its own rig", () => {
    const plan = starterPlan(kit({ midi_channel: 2 }), CAPTAIN_10, 2, choice, []);
    expect(plan.create.map(({ bank, slot }) => `${bank}/${slot}`)).toEqual(
      ["1/1", "1/2", "1/3", "1/4", "1/5", "2/1", "2/2", "2/3", "2/4", "2/5"]);
    expect(plan.existing).toEqual([]);
    const lead = plan.create[8];
    expect(lead.patch.name).toBe("Rig 2-4");
    expect(lead.patch.on_enter).toEqual({ messages: [{ type: "kemper_rig", bank: 2, rig: 4, channel: 2 }] });
    expect(lead.patch.bindings.map(binding => binding.switch)).toEqual(["1", "2", "3", "4", "up"]);
  });

  it("gives each patch its own copy of the bindings", () => {
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, []);
    plan.create[0].patch.bindings[0].label = "changed";
    expect(plan.create[1].patch.bindings[0].label).toBe("FX A");
    expect(plan.bindings[0].label).toBe("FX A");
  });

  it("keeps the places that have a patch and leaves patches outside the banks alone", () => {
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice,
      [{ bank: 1, slot: 2 }, { bank: 1, slot: 7 }, { bank: 3, slot: 1 }]);
    expect(plan.create.map(({ slot }) => slot)).toEqual([1, 3, 4, 5]);
    expect(plan.existing).toEqual([{ bank: 1, slot: 2 }]);
  });

  it("puts the rig switches into the navigation row and changes nothing else in the settings", () => {
    const device = {
      midi_channel: 4, bank_count: 3, rigs_per_bank: 5, patch_link: { locked_slots: [2] },
      preset_navigation: { bank_colors: { "1": "#ff0000" }, switches: { "1": 4, A: 9, ghost: 2 } },
    };
    const plan = starterPlan(kit(device), CAPTAIN_10, 1, choice, []);
    expect(plan.deviceChanged).toBe(true);
    expect(plan.device).toEqual({
      ...device,
      preset_navigation: {
        bank_colors: { "1": "#ff0000" },
        // "ghost" is a switch of another pedal model: kept. "1" was a rig switch and is an effect now: gone.
        switches: { ghost: 2, A: 1, B: 2, C: 3, D: 4, down: 5 },
      },
    });
    expect(device.preset_navigation.switches).toEqual({ "1": 4, A: 9, ghost: 2 });
  });

  it("has no settings to write when the navigation row is already as chosen", () => {
    const device = { preset_navigation: { switches: navigationSwitches(CAPTAIN_10, choice) } };
    expect(starterPlan(kit(device), CAPTAIN_10, 1, choice, []).deviceChanged).toBe(false);
  });

  it.each([0, 26, 1.5, NaN, "3", null])("writes nothing for %s banks", banks => {
    expect(starterBanks(kit(), banks)).toBeNull();
    expect(starterPlan(kit(), CAPTAIN_10, banks as number, choice, []).create).toEqual([]);
  });

  it("accepts every bank the Kemper has", () => {
    expect(starterBanks(kit(), 25)).toBe(25);
    expect(starterPlan(kit(), CAPTAIN_10, 25, choice, []).create).toHaveLength(125);
  });
});

describe("an existing patch that gets the layout's switches", () => {
  const plan = starterPlan(kit(), CAPTAIN_10, 1, defaultChoice(kit(), CAPTAIN_10), [{ bank: 1, slot: 1 }]);
  const rig = { type: "kemper_rig", bank: 1, rig: 1, channel: 1 };

  it("keeps its name, colour, On exit and what it sends on enter", () => {
    const patch: Patch = {
      name: "CLEAN", tft_color: "#123456",
      on_enter: { messages: [{ type: "pc", program: 9, channel: 1 }] },
      on_exit: { messages: [{ type: "cc", cc: 1, value: 0, channel: 1 }] },
      bindings: [{ switch: "A", mode: "tap", label: "old", actions: { press: { messages: [] } } }],
    };
    const next = withStarterSwitches(plan, patch, rig);
    expect(next).toMatchObject({ name: "CLEAN", tft_color: "#123456", on_enter: patch.on_enter, on_exit: patch.on_exit });
    expect(next.bindings.map(binding => binding.switch)).toEqual(["1", "2", "3", "4", "up"]);
    expect(patch.bindings).toHaveLength(1);
  });

  it("gets the rig select when it sent nothing on enter", () => {
    for (const patch of [{ bindings: [] }, { on_enter: { messages: [] }, bindings: [] }] as Patch[]) {
      expect(withStarterSwitches(plan, patch, rig).on_enter).toEqual({ messages: [rig] });
    }
    expect(withStarterSwitches(plan, { bindings: [] }, null).on_enter).toBeUndefined();
  });

  it("keeps the bindings of switches this pedal does not have", () => {
    const mini = starterPlan(kit(), MINI_6, 1, defaultChoice(kit(), MINI_6), []);
    const patch: Patch = { bindings: [
      { switch: "down", mode: "tap", label: "from a 10-switch backup", actions: { press: { messages: [] } } },
      { switch: "3", mode: "tap", label: "old", actions: { press: { messages: [] } } },
    ] };
    const next = withStarterSwitches(mini, patch, null);
    expect(next.bindings.map(binding => [binding.switch, binding.label])).toEqual([["3", "Bank"], ["down", "from a 10-switch backup"]]);
  });
});

describe("a run", () => {
  function pedal(stored: Record<string, Patch> = {}, failAt = Infinity) {
    const sent: StarterMessage[] = [];
    const saved: Record<string, Patch> = { ...stored };
    const drafts: Record<string, Patch> = {};
    const progress: string[] = [];
    let globals = 0;
    const io = {
      async send(message: StarterMessage) {
        if (sent.length >= failAt) throw new Error("error: storage_full");
        sent.push(message);
        const id = `${message.bank}/${message.slot}`;
        if (message.type === "PUT_PATCH") { drafts[id] = message.patch as Patch; return { type: "ACK" }; }
        if (message.type === "SAVE_NOW") { saved[id] = drafts[id]; delete drafts[id]; return { type: "SAVED" }; }
        if (message.type === "GET_PATCH") return saved[id] ? { type: "PATCH", patch: saved[id] } : { type: "ACK" };
        throw new Error(`unexpected ${message.type}`);
      },
      async putGlobal() { globals += 1; },
      progress(done: number, total: number) { progress.push(`${done}/${total}`); },
    };
    return { io, sent, saved, drafts, progress, globals: () => globals };
  }
  const choice = defaultChoice(kit(), CAPTAIN_10);

  it("saves the settings, then writes and saves each patch in turn", async () => {
    const target = pedal();
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, []);
    await expect(applyStarterLayout(kit(), plan, false, target.io)).resolves.toEqual({ created: 5, updated: 0 });
    expect(target.globals()).toBe(1);
    expect(target.sent.map(message => `${message.type} ${message.bank}/${message.slot}`)).toEqual([
      "PUT_PATCH 1/1", "SAVE_NOW 1/1", "PUT_PATCH 1/2", "SAVE_NOW 1/2", "PUT_PATCH 1/3", "SAVE_NOW 1/3",
      "PUT_PATCH 1/4", "SAVE_NOW 1/4", "PUT_PATCH 1/5", "SAVE_NOW 1/5",
    ]);
    expect(target.drafts).toEqual({});
    expect(target.progress).toEqual(["0/5", "1/5", "2/5", "3/5", "4/5", "5/5"]);
  });

  it("never leaves more than one patch unsaved, however many banks", async () => {
    const target = pedal();
    let most = 0;
    const send = target.io.send;
    target.io.send = async message => { const reply = await send(message); most = Math.max(most, Object.keys(target.drafts).length); return reply; };
    const plan = starterPlan(kit(), CAPTAIN_10, 25, choice, []);
    await expect(applyStarterLayout(kit(), plan, false, target.io)).resolves.toEqual({ created: 125, updated: 0 });
    expect(most).toBe(1);
    expect(Object.keys(target.saved)).toHaveLength(125);
  });

  it("does not touch the settings when the navigation row is already as chosen", async () => {
    const target = pedal();
    const ready = kit({ preset_navigation: { switches: navigationSwitches(CAPTAIN_10, choice) } });
    await applyStarterLayout(ready, starterPlan(ready, CAPTAIN_10, 1, choice, []), false, target.io);
    expect(target.globals()).toBe(0);
  });

  it("keeps existing patches as they are unless asked", async () => {
    const mine: Patch = { name: "MINE", bindings: [{ switch: "A", mode: "tap", actions: { press: { messages: [] } } }] };
    const target = pedal({ "1/2": mine });
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, [{ bank: 1, slot: 2 }]);
    await expect(applyStarterLayout(kit(), plan, false, target.io)).resolves.toEqual({ created: 4, updated: 0 });
    expect(target.saved["1/2"]).toBe(mine);
    expect(target.sent.some(message => message.type === "GET_PATCH")).toBe(false);
  });

  it("gives existing patches the switches when asked, after the new ones", async () => {
    const target = pedal({ "1/2": { name: "MINE", bindings: [{ switch: "A", mode: "tap", actions: { press: { messages: [] } } }] } });
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, [{ bank: 1, slot: 2 }]);
    await expect(applyStarterLayout(kit(), plan, true, target.io)).resolves.toEqual({ created: 4, updated: 1 });
    expect(target.sent.slice(-3).map(message => `${message.type} ${message.bank}/${message.slot}`))
      .toEqual(["GET_PATCH 1/2", "PUT_PATCH 1/2", "SAVE_NOW 1/2"]);
    expect(target.saved["1/2"]).toMatchObject({
      name: "MINE", on_enter: { messages: [{ type: "kemper_rig", bank: 1, rig: 2 }] },
    });
    expect(target.saved["1/2"].bindings.map(binding => binding.switch)).toEqual(["1", "2", "3", "4", "up"]);
    expect(target.progress[target.progress.length - 1]).toBe("5/5");
  });

  it("stops at the first failure and says how far it came", async () => {
    const target = pedal({}, 5);        // the third patch is written but cannot be saved
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, []);
    const failure = await applyStarterLayout(kit(), plan, false, target.io).catch(error => error);
    expect(failure).toBeInstanceOf(StarterLayoutError);
    expect(failure).toMatchObject({ message: "error: storage_full", result: { created: 2, updated: 0 }, total: 5 });
    expect(Object.keys(target.saved)).toEqual(["1/1", "1/2"]);
  });

  it("stops when the settings cannot be saved, before any patch", async () => {
    const target = pedal();
    target.io.putGlobal = async () => { throw new Error("timeout: PUT_GLOBAL#4"); };
    const failure = await applyStarterLayout(kit(), starterPlan(kit(), CAPTAIN_10, 1, choice, []), false, target.io).catch(error => error);
    expect(failure).toMatchObject({ result: { created: 0, updated: 0 } });
    expect(target.sent).toEqual([]);
  });

  it("stops when an existing patch cannot be read", async () => {
    const target = pedal();        // the list said 1/2 exists; the pedal has nothing there
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, [{ bank: 1, slot: 2 }]);
    const failure = await applyStarterLayout(kit(), plan, true, target.io).catch(error => error);
    expect(failure).toMatchObject({ message: "Patch 1/2 could not be read.", result: { created: 4, updated: 0 }, total: 5 });
  });

  it("continues where a stopped run ended, because written patches are kept", async () => {
    const target = pedal({}, 5);
    await applyStarterLayout(kit(), starterPlan(kit(), CAPTAIN_10, 1, choice, []), false, target.io).catch(() => {});
    const again = pedal(target.saved);
    const places = Object.keys(target.saved).map(id => ({ bank: Number(id.split("/")[0]), slot: Number(id.split("/")[1]) }));
    const plan = starterPlan(kit(), CAPTAIN_10, 1, choice, places);
    await expect(applyStarterLayout(kit(), plan, false, again.io)).resolves.toEqual({ created: 3, updated: 0 });
    expect(Object.keys(again.saved).sort()).toEqual(["1/1", "1/2", "1/3", "1/4", "1/5"]);
  });
});

describe("the role constants", () => {
  it("are roles of the kit", () => {
    const ids = kit().roles.map(role => role.id);
    for (const role of [ROLE_NONE, ROLE_BANK_BOTH, ROLE_TUNER]) expect(ids).toContain(role);
  });
});
