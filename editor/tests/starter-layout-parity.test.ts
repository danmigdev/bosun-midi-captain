// Cross-checks the starter layout against the message schemas the firmware is
// built with. The editor's own tests use small made-up manifests; this one
// reads the real schemas, so a renamed message or parameter cannot leave the
// starter writing something the pedal does not understand.
// Lives under tests/ because it reads repository files with Node APIs.
import { describe, expect, it } from "vitest";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { CAPTAIN_10, MINI_6 } from "../src/lib/hardware";
import type { Manifest, MessageSchema, MidiMessage } from "../src/lib/protocol";
import { defaultChoice, starterKit, starterPlan } from "../src/lib/starter-layout";

// Vitest runs from editor/ (jsdom gives this module no file URL).
const schema = (name: string) => JSON.parse(readFileSync(resolve(process.cwd(), `../firmware/schemas/${name}.json`), "utf8"));
const manifest: Manifest = { core_messages: schema("core"), plugins: { kemper_player: schema("kemper_player") } };
const known: Record<string, MessageSchema> = { ...manifest.core_messages, ...manifest.plugins.kemper_player.messages };

function expectValid(message: MidiMessage) {
  const definition = known[message.type];
  expect(definition, `message type ${message.type}`).toBeDefined();
  for (const [name, value] of Object.entries(message)) {
    if (name === "type") continue;
    const param = definition.params[name];
    expect(param, `${message.type}.${name}`).toBeDefined();
    if (param.type === "enum") expect(param.values, `${message.type}.${name}`).toContain(value);
    if (param.type === "int") {
      expect(Number.isInteger(value), `${message.type}.${name}`).toBe(true);
      expect(value as number).toBeGreaterThanOrEqual(param.min ?? -Infinity);
      expect(value as number).toBeLessThanOrEqual(param.max ?? Infinity);
    }
  }
}

describe("starter layout against the firmware's schemas", () => {
  const kit = starterKit(manifest, "kemper_player", { midi_channel: 16 })!;

  it("finds the Kemper Player's rig select, effect slots, tuner and tap tempo", () => {
    expect(kit.select).toMatchObject({ type: "kemper_rig", maxBank: 25, maxRig: 5 });
    expect(kit.roles.map(role => role.id)).toEqual([
      "", "rig:1", "rig:2", "rig:3", "rig:4", "rig:5",
      "fx:A", "fx:B", "fx:C", "fx:D", "fx:X", "fx:Mod", "fx:Delay", "fx:Reverb",
      "bank_both", "bank_up", "bank_down", "tuner", "tap",
    ]);
  });

  it.each([CAPTAIN_10, MINI_6])("writes only messages the firmware declares, with values in range, on the $name", hardware => {
    // Every role once, spread over as many layouts as the pedal needs.
    const roles = kit.roles.map(role => role.id);
    let checked = 0;
    for (let start = 0; start < roles.length; start += hardware.switches.length) {
      const choice = Object.fromEntries(hardware.switches.map((sw, index) => [sw, roles[start + index] ?? ""]));
      const plan = starterPlan(kit, hardware, kit.select.maxBank, choice, []);
      expect(plan.create).toHaveLength(kit.select.maxBank * kit.rigs);
      for (const { patch } of [plan.create[0], plan.create[plan.create.length - 1]]) {
        for (const message of patch.on_enter!.messages) { expectValid(message); checked += 1; }
        for (const binding of patch.bindings) {
          for (const action of Object.values(binding.actions)) {
            for (const message of action.messages) { expectValid(message); checked += 1; }
          }
        }
      }
    }
    expect(checked).toBeGreaterThan(roles.length);
  });

  it("offers a layout by default that the firmware's action names can run", () => {
    // firmware/src/runtime.c: action_names
    const runtime = readFileSync(resolve(process.cwd(), "../firmware/src/runtime.c"), "utf8");
    const actions = [...runtime.split("action_names[6] = {", 2)[1].split("};", 1)[0].matchAll(/"([a-z_]+)"/g)].map(m => m[1]);
    expect(actions).toHaveLength(6);
    const modes = [...runtime.split("mode_names[", 2)[1].split("};", 1)[0].matchAll(/"([a-z_]+)"/g)].map(m => m[1]);
    for (const hardware of [CAPTAIN_10, MINI_6]) {
      const plan = starterPlan(kit, hardware, 1, defaultChoice(kit, hardware), []);
      for (const binding of plan.bindings) {
        expect(hardware.switches).toContain(binding.switch);
        expect(modes).toContain(binding.mode);
        for (const action of Object.keys(binding.actions)) expect(actions).toContain(action);
      }
    }
  });
});
