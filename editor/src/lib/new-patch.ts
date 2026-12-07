// A new patch, and the rig it loads.
//
// On a Kemper the firmware pairs a patch with the rig of the same bank and
// slot: it expects that rig when the patch is entered and follows the Kemper
// to that patch. Nothing is sent by that pairing, though: the rig is loaded by
// a rig-select message in the patch's On enter. A new patch gets that message
// here, so stepping on it loads its rig without any setup.

import { defaultMessageFromSchema, type Manifest, type MessageSchema, type MidiMessage, type Patch } from "./protocol";
import { filterManifestForProfile } from "./profile-message-types";

/** The message that selects a rig by bank and rig number, with its ranges. */
export interface RigSelect {
  /** Message type id, e.g. "kemper_rig". */
  type: string;
  schema: MessageSchema;
  maxBank: number;
  maxRig: number;
}

function intMax(param: { type?: string; max?: number } | undefined): number | null {
  return param?.type === "int" && typeof param.max === "number" && param.max >= 1 ? param.max : null;
}

/** The active profile's rig-select message: the first one that takes a `bank`
 * and a `rig`. `null` when the profile has none - a Generic MIDI profile, or a
 * PROFILER in Browse mode, where the message does not apply and is not
 * offered (see filterManifestForProfile). */
export function rigSelect(
  manifest: Manifest | null | undefined,
  activeKind: string,
  device?: Record<string, unknown> | null,
): RigSelect | null {
  if (!manifest || !activeKind) return null;
  const plugin = filterManifestForProfile(manifest, activeKind, device).plugins[activeKind];
  for (const [type, schema] of Object.entries(plugin?.messages ?? {})) {
    const maxBank = intMax(schema.params?.bank);
    const maxRig = intMax(schema.params?.rig);
    if (maxBank !== null && maxRig !== null) return { type, schema, maxBank, maxRig };
  }
  return null;
}

/** The profile's MIDI channel (Settings, MIDI), or 1 when it is not usable. */
export function profileChannel(device?: Record<string, unknown> | null): number {
  const channel = device?.midi_channel;
  return typeof channel === "number" && Number.isInteger(channel) && channel >= 1 && channel <= 16 ? channel : 1;
}

/** Put a message on the profile's channel, when it has a channel at all. */
export function onChannel(message: MidiMessage, channel: number): MidiMessage {
  return "channel" in message ? { ...message, channel } : message;
}

/** The message that loads the rig of one place, on the profile's channel.
 * `null` without a rig select, and for a place outside its ranges. */
export function rigSelectMessage(
  select: RigSelect | null,
  device: Record<string, unknown> | null | undefined,
  bank: number,
  slot: number,
): MidiMessage | null {
  if (!select || !Number.isInteger(bank) || !Number.isInteger(slot)) return null;
  if (bank < 1 || bank > select.maxBank || slot < 1 || slot > select.maxRig) return null;
  return onChannel(
    { ...defaultMessageFromSchema(select.type, select.schema), bank, rig: slot },
    profileChannel(device),
  );
}

/** A new patch. Its switches start unbound: an unbound switch is free for the
 * Preset navigation row, and the editor offers "Create binding" on it. */
export function blankPatch(name: string, onEnter?: MidiMessage | null): Patch {
  return {
    name,
    tft_color: "#00ff88",
    ...(onEnter ? { on_enter: { messages: [onEnter] } } : {}),
    bindings: [],
  };
}

/** A new patch for one place of the active profile: it loads the rig of that
 * place where the profile can select one. */
export function newPatchAt(
  name: string,
  bank: number,
  slot: number,
  manifest: Manifest | null | undefined,
  activeKind: string,
  device?: Record<string, unknown> | null,
): Patch {
  return blankPatch(name, rigSelectMessage(rigSelect(manifest, activeKind, device), device, bank, slot));
}
