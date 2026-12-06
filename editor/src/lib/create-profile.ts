import { cmd, sendAndAwait } from './protocol';
import { readKemperSetup, type KemperSetup } from './setup-guide';

/** Profile id suggested for a profile name: lowercase letters, digits and
 *  dashes, within the firmware's 32-byte id limit. */
export function profileIdFromName(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 32).replace(/^-+|-+$/g, '');
}

/** Make a profile the active one. CREATE_PROFILE only stores a profile: the
 *  pedal plays it after SWITCH_PROFILE, which restarts the pedal. App's
 *  "profile-switched" handler then reconnects and reads everything again, as it
 *  does after a switch from the profile menu or an import as a new profile. */
export async function activateProfile(id: string): Promise<void> {
  await cmd.switchProfile(id);
  window.dispatchEvent(new CustomEvent('profile-switched', { detail: { profile_id: id } }));
}

export async function createConfiguredProfile(id: string, name: string, kind: string, color: string,
  setup: KemperSetup = readKemperSetup()): Promise<void> {
  await cmd.createProfile(id, name, kind, color);
  if (kind !== 'kemper_head') return;
  try {
    const reply = await sendAndAwait({ type: 'GET_GLOBAL', profile: id });
    if (reply.type !== 'GLOBAL' || !reply.device || typeof reply.device !== 'object' ||
        (reply as { profile?: string }).profile !== id) throw new Error('Profile identity could not be verified');
    await sendAndAwait({ type: 'PUT_GLOBAL', profile: id, device: {
      ...reply.device, kemper: { generation: setup.generation, mode: setup.mode },
    } });
  } catch (error) {
    throw new Error(`Profile "${name}" was created, but its PROFILER settings could not be saved. Open its settings and select ${setup.generation} / ${setup.mode}. ${String(error)}`);
  }
}
