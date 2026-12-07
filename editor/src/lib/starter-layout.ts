// Starter layout: one step that sets a profile up to follow the Kemper.
//
// Bosun keeps a patch per rig. The starter writes those patches for the banks
// the player uses, with the same switches in each: the player says once what
// every switch does, as on a controller with one global layout. Rig switches
// go into the Preset navigation row; everything else is a binding repeated in
// each patch. Existing patches are kept unless the player asks otherwise, so a
// second run only adds what is missing.

import { defaultMessageFromSchema, type Binding, type Manifest, type MidiMessage, type Patch } from "./protocol";
import { filterManifestForProfile } from "./profile-message-types";
import { RECIPES, findPluginMessageType, pluginTapTempoType, pluginTunerType, type RecipeCtx } from "./recipes";
import { blankPatch, onChannel, profileChannel, rigSelect, rigSelectMessage, type RigSelect } from "./new-patch";
import { defaultLedFor } from "./switch-colors";
import type { HardwareLayout } from "./hardware";

/** A Kemper bank has five rigs, whatever the profile's grid shows. */
export const STARTER_RIGS_PER_BANK = 5;
/** Banks offered at first: enough to try, quick to write. */
export const STARTER_DEFAULT_BANKS = 5;

export const ROLE_NONE = "";
export const ROLE_BANK_BOTH = "bank_both";
export const ROLE_BANK_UP = "bank_up";
export const ROLE_BANK_DOWN = "bank_down";
export const ROLE_TUNER = "tuner";
export const ROLE_TAP = "tap";

/** One thing a switch can do in the layout. */
export interface StarterRole {
  id: string;
  label: string;
  /** Heading in the picker; "" for the entry without one. */
  group: string;
}

/** What the starter can do for one profile. */
export interface StarterKit {
  select: RigSelect;
  /** Rigs of a bank the layout writes patches for. */
  rigs: number;
  roles: StarterRole[];
  /** MIDI channel of the profile. */
  channel: number;
  ctx: RecipeCtx;
  device: Record<string, unknown>;
  /** The message that turns an effect slot on and off, when the profile has one. */
  effectType?: string;
}

/** Switch id to role id, one entry for every switch of the pedal. */
export type StarterChoice = Record<string, string>;

const rigRole = (rig: number) => `rig:${rig}`;
const effectRole = (slot: string) => `fx:${slot}`;

/** The rig number of a rig role, or 0. */
export function roleRig(role: string): number {
  const match = /^rig:(\d+)$/.exec(role ?? "");
  return match ? Number(match[1]) : 0;
}

function roleEffect(role: string): string | null {
  return role?.startsWith("fx:") ? role.slice(3) : null;
}

/** The effect slots the profile's on/off message knows, in its order. */
function effectSlots(ctx: RecipeCtx, type: string | undefined): string[] {
  const schema = type ? ctx.manifest.plugins[ctx.activeKind]?.messages[type] : undefined;
  const values = (schema?.params?.value?.values ?? []).map(String);
  if (!values.includes("on") || !values.includes("off")) return [];
  return (schema?.params?.slot?.values ?? []).map(String);
}

/** The starter for the active profile, or `null` where it cannot select a rig
 * by bank and number (Generic MIDI, a PROFILER in Browse mode, no manifest). */
export function starterKit(
  manifest: Manifest | null | undefined,
  activeKind: string,
  device: Record<string, unknown> | null | undefined,
): StarterKit | null {
  const select = rigSelect(manifest, activeKind, device);
  if (!manifest || !select) return null;
  const ctx: RecipeCtx = { activeKind, manifest: filterManifestForProfile(manifest, activeKind, device) };
  const rigs = Math.min(STARTER_RIGS_PER_BANK, select.maxRig);
  const effectType = findPluginMessageType(ctx, "_effect_toggle");
  const slots = effectSlots(ctx, effectType);
  const roles: StarterRole[] = [
    { id: ROLE_NONE, label: "Nothing", group: "" },
    ...Array.from({ length: rigs }, (_, index) => ({ id: rigRole(index + 1), label: `Rig ${index + 1}`, group: "Load a rig" })),
    ...slots.map(slot => ({ id: effectRole(slot), label: `Effect ${slot}`, group: "Effect on / off" })),
    // Short enough for the picker's narrow columns; the dialog says what a hold does.
    { id: ROLE_BANK_BOTH, label: "Bank up/down", group: "Change bank" },
    { id: ROLE_BANK_UP, label: "Bank up", group: "Change bank" },
    { id: ROLE_BANK_DOWN, label: "Bank down", group: "Change bank" },
    ...(pluginTunerType(ctx) ? [{ id: ROLE_TUNER, label: "Tuner", group: "More" }] : []),
    ...(pluginTapTempoType(ctx) ? [{ id: ROLE_TAP, label: "Tap tempo", group: "More" }] : []),
  ];
  return {
    select, rigs, roles, ctx, channel: profileChannel(device), device: device ?? {},
    ...(slots.length ? { effectType } : {}),
  };
}

/** The layout offered at first. The bottom row loads the rigs; rigs that do
 * not fit there continue on the rows above. Of the switches left, the last one
 * changes bank and the others turn effect slots on and off, in the order the
 * Kemper names them. */
export function defaultChoice(kit: StarterKit, hardware: HardwareLayout): StarterChoice {
  const rows = hardware.rows.length ? hardware.rows : [hardware.switches];
  const order = [...rows[rows.length - 1], ...rows.slice(0, -1).flat()];
  const choice: StarterChoice = Object.fromEntries(hardware.switches.map(sw => [sw, ROLE_NONE]));
  const rest = order.slice(kit.rigs);
  order.slice(0, kit.rigs).forEach((sw, index) => { choice[sw] = rigRole(index + 1); });
  const bank = rest.pop();
  if (bank !== undefined) choice[bank] = ROLE_BANK_BOTH;
  const effects = kit.roles.filter(role => roleEffect(role.id) !== null);
  rest.forEach((sw, index) => { if (effects[index]) choice[sw] = effects[index].id; });
  return choice;
}

/** A stored or edited choice made whole for this pedal and profile: every
 * switch of the pedal has a role the profile offers; anything else falls back
 * to the default for that switch. */
export function resolveChoice(kit: StarterKit, hardware: HardwareLayout, stored: unknown): StarterChoice {
  const fallback = defaultChoice(kit, hardware);
  if (!stored || typeof stored !== "object" || Array.isArray(stored)) return fallback;
  const known = new Set(kit.roles.map(role => role.id));
  const given = stored as Record<string, unknown>;
  return Object.fromEntries(hardware.switches.map(sw => {
    const role = given[sw];
    return [sw, typeof role === "string" && known.has(role) ? role : fallback[sw]];
  }));
}

const STORAGE_KEY = "BOSUN_STARTER_LAYOUT";

/** The choice last used on this pedal model, kept by the app. */
export function loadChoice(kit: StarterKit, hardware: HardwareLayout): StarterChoice {
  let stored: unknown = null;
  try { stored = (JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null") as Record<string, unknown> | null)?.[hardware.model]; }
  catch { /* unreadable: use the defaults */ }
  return resolveChoice(kit, hardware, stored);
}

export function saveChoice(hardware: HardwareLayout, choice: StarterChoice): void {
  try {
    const all = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null") as Record<string, unknown> | null;
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      ...(all && typeof all === "object" && !Array.isArray(all) ? all : {}), [hardware.model]: choice,
    }));
  } catch { /* storage unavailable: the choice is simply not remembered */ }
}

/** Switch to rig number, for the Preset navigation row. */
export function navigationSwitches(hardware: HardwareLayout, choice: StarterChoice): Record<string, number> {
  const out: Record<string, number> = {};
  for (const sw of hardware.switches) {
    const rig = roleRig(choice[sw]);
    if (rig > 0) out[sw] = rig;
  }
  return out;
}

function recipeBinding(kit: StarterKit, recipe: string, role: string, sw: string): Binding | null {
  return RECIPES.find(r => r.id === recipe)?.build({ [role]: sw }, kit.ctx)[0] ?? null;
}

function effectBinding(kit: StarterKit, sw: string, slot: string): Binding | null {
  const schema = kit.effectType ? kit.ctx.manifest.plugins[kit.ctx.activeKind]?.messages[kit.effectType] : undefined;
  if (!kit.effectType || !schema) return null;
  const message = (value: string): MidiMessage => ({ ...defaultMessageFromSchema(kit.effectType!, schema), slot, value });
  return {
    switch: sw,
    mode: "latched",
    label: slot.length === 1 ? `FX ${slot}` : slot,
    actions: { toggle_on: { messages: [message("on")] }, toggle_off: { messages: [message("off")] } },
  };
}

function bankBinding(sw: string): Binding {
  return {
    switch: sw,
    mode: "long_press_alt",
    label: "Bank",
    actions: {
      press: { messages: [{ type: "captain_bank_step", delta: 1 }] },
      long_press: { messages: [{ type: "captain_bank_step", delta: -1 }] },
    },
  };
}

function roleBinding(kit: StarterKit, sw: string, role: string): Binding | null {
  const slot = roleEffect(role);
  if (slot !== null) return effectBinding(kit, sw, slot);
  switch (role) {
    case ROLE_BANK_BOTH: return bankBinding(sw);
    case ROLE_BANK_UP: return recipeBinding(kit, "bank_nav", "bankUp", sw);
    case ROLE_BANK_DOWN: return recipeBinding(kit, "bank_nav", "bankDown", sw);
    case ROLE_TUNER: return recipeBinding(kit, "tuner", "switch", sw);
    case ROLE_TAP: return recipeBinding(kit, "tap_tempo", "switch", sw);
    default: return null;        // a rig switch or nothing: unbound
  }
}

/** The bindings every patch of the layout gets, in the pedal's switch order.
 * Rig switches have none: an unbound switch is what the navigation row uses. */
export function starterBindings(kit: StarterKit, hardware: HardwareLayout, choice: StarterChoice): Binding[] {
  const bindings: Binding[] = [];
  for (const sw of hardware.switches) {
    const binding = roleBinding(kit, sw, choice[sw] ?? ROLE_NONE);
    if (!binding) continue;
    bindings.push({
      ...binding,
      led: { on: defaultLedFor(sw) },
      actions: Object.fromEntries(Object.entries(binding.actions).map(([key, action]) =>
        [key, { messages: action.messages.map(message => onChannel(message, kit.channel)) }])),
    });
  }
  return bindings;
}

export interface StarterPlace { bank: number; slot: number }

export interface StarterPlan {
  /** The profile's settings with the rig switches in the navigation row. */
  device: Record<string, unknown>;
  /** False when the navigation row is already as chosen: nothing to write. */
  deviceChanged: boolean;
  bindings: Binding[];
  /** Patches to write at places that are free. */
  create: Array<StarterPlace & { patch: Patch }>;
  /** Places in these banks that have a patch already. */
  existing: StarterPlace[];
  /** Switches of this pedal: bindings of other switches are kept in a patch. */
  switches: string[];
}

function sameSwitches(a: Record<string, unknown>, b: Record<string, unknown>): boolean {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(key => a[key] === b[key]);
}

/** Whole number of banks the profile's Kemper has, or `null`. */
export function starterBanks(kit: StarterKit, value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value >= 1 && value <= kit.select.maxBank ? value : null;
}

/** Everything one run would write. Pure: nothing is sent. */
export function starterPlan(
  kit: StarterKit,
  hardware: HardwareLayout,
  banks: number,
  choice: StarterChoice,
  patches: ReadonlyArray<StarterPlace>,
): StarterPlan {
  const bindings = starterBindings(kit, hardware, choice);
  const navigation = (kit.device.preset_navigation && typeof kit.device.preset_navigation === "object"
    ? kit.device.preset_navigation : {}) as { switches?: Record<string, number> };
  const before = navigation.switches ?? {};
  // Slots stored for switches this pedal lacks never fire here and are the
  // player's to remove (Settings lists them); the pedal's own are replaced.
  const switches = {
    ...Object.fromEntries(Object.entries(before).filter(([sw]) => !hardware.switches.includes(sw))),
    ...navigationSwitches(hardware, choice),
  };
  const used = new Set(patches.map(place => `${place.bank}/${place.slot}`));
  const create: StarterPlan["create"] = [];
  const existing: StarterPlace[] = [];
  for (let bank = 1; bank <= (starterBanks(kit, banks) ?? 0); bank++) {
    for (let slot = 1; slot <= kit.rigs; slot++) {
      if (used.has(`${bank}/${slot}`)) { existing.push({ bank, slot }); continue; }
      create.push({ bank, slot, patch: {
        ...blankPatch(`Rig ${bank}-${slot}`, rigSelectMessage(kit.select, kit.device, bank, slot)),
        bindings: structuredClone(bindings),
      } });
    }
  }
  return {
    device: { ...kit.device, preset_navigation: { ...navigation, switches } },
    deviceChanged: !sameSwitches(before, switches),
    bindings, create, existing,
    switches: [...hardware.switches],
  };
}

/** An existing patch with the layout's switches. Its name, colours, On exit
 * and expression stay; so do bindings of switches this pedal does not have. A
 * patch that sends nothing on enter gets the rig select of its place, without
 * which stepping on it would not load its rig. */
export function withStarterSwitches(plan: StarterPlan, patch: Patch, onEnter: MidiMessage | null): Patch {
  const kept = (patch.bindings ?? []).filter(binding => !plan.switches.includes(binding.switch));
  return {
    ...patch,
    ...(onEnter && !patch.on_enter?.messages?.length ? { on_enter: { messages: [onEnter] } } : {}),
    bindings: [...structuredClone(plan.bindings), ...kept],
  };
}

export type StarterMessage = { type: string; [key: string]: unknown };

export interface StarterIo {
  /** Send one command and resolve with its reply; reject on an error reply. */
  send(message: StarterMessage): Promise<{ type: string; patch?: unknown }>;
  /** Save the profile's settings. */
  putGlobal(device: Record<string, unknown>): Promise<unknown>;
  progress?(done: number, total: number): void;
}

export interface StarterResult { created: number; updated: number }

/** How a run ended, for whoever shows the patches. `wasEmpty`: the profile
 * had no patch when the run began, so the pedal plays none yet. */
export interface StarterOutcome extends StarterResult { complete: boolean; wasEmpty: boolean }

/** A run that stopped part way. What was written stays written and saved. */
export class StarterLayoutError extends Error {
  constructor(reason: unknown, readonly result: StarterResult, readonly total: number) {
    super(String(reason instanceof Error ? reason.message : reason));
    this.name = "StarterLayoutError";
  }
}

/** Write a plan to the pedal. Each patch is saved as soon as it is written, as
 * a backup restore does: the pedal holds at most 128 unsaved patches, and a
 * later Discard must not take the layout away. The first failure stops the
 * run; because existing patches are kept, running it again continues. */
export async function applyStarterLayout(
  kit: StarterKit,
  plan: StarterPlan,
  replaceExisting: boolean,
  io: StarterIo,
): Promise<StarterResult> {
  const result: StarterResult = { created: 0, updated: 0 };
  const total = plan.create.length + (replaceExisting ? plan.existing.length : 0);
  const done = () => io.progress?.(result.created + result.updated, total);
  const write = async (bank: number, slot: number, patch: Patch) => {
    await io.send({ type: "PUT_PATCH", bank, slot, patch });
    await io.send({ type: "SAVE_NOW", bank, slot });
  };
  try {
    done();
    if (plan.deviceChanged) await io.putGlobal(plan.device);
    for (const { bank, slot, patch } of plan.create) {
      await write(bank, slot, patch);
      result.created += 1;
      done();
    }
    if (replaceExisting) {
      for (const { bank, slot } of plan.existing) {
        const reply = await io.send({ type: "GET_PATCH", bank, slot });
        if (reply.type !== "PATCH" || !reply.patch || typeof reply.patch !== "object") {
          throw new Error(`Patch ${bank}/${slot} could not be read.`);
        }
        await write(bank, slot, withStarterSwitches(plan, reply.patch as Patch,
          rigSelectMessage(kit.select, kit.device, bank, slot)));
        result.updated += 1;
        done();
      }
    }
  } catch (error) {
    throw new StarterLayoutError(error, result, total);
  }
  return result;
}
