import { beforeEach, expect, it, vi } from 'vitest';
const mocks = vi.hoisted(() => ({ create: vi.fn(), request: vi.fn(), switchTo: vi.fn() }));
vi.mock('./protocol', () => ({ cmd: { createProfile: mocks.create, switchProfile: mocks.switchTo }, sendAndAwait: mocks.request }));
import { activateProfile, createConfiguredProfile, profileIdFromName } from './create-profile';
beforeEach(() => { vi.resetAllMocks(); localStorage.clear(); });
it('creates PROFILER settings on the new profile without changing another profile', async () => {
  mocks.request.mockResolvedValueOnce({ type: 'GLOBAL', profile: 'stage', device: { midi_channel: 3, custom: 42 } });
  await createConfiguredProfile('stage', 'Stage', 'kemper_head', '#123456',
    { target: 'stage', generation: 'MK2', mode: 'browse', connection: 'din' });
  expect(mocks.request).toHaveBeenLastCalledWith({ type: 'PUT_GLOBAL', profile: 'stage', device: {
    midi_channel: 3, custom: 42, kemper: { generation: 'MK2', mode: 'browse' },
  } });
});
it('stops when the response belongs to another profile', async () => {
  mocks.request.mockResolvedValue({ type: 'GLOBAL', profile: 'other', device: {} });
  await expect(createConfiguredProfile('stage', 'Stage', 'kemper_head', '')).rejects.toThrow('was created');
  expect(mocks.request).toHaveBeenCalledTimes(1);
});
it('does not create again or write settings when creation fails', async () => {
  mocks.create.mockRejectedValue(new Error('already exists'));
  await expect(createConfiguredProfile('stage', 'Stage', 'kemper_head', '')).rejects.toThrow('already exists');
  expect(mocks.request).not.toHaveBeenCalled();
});
it('switches the pedal to a profile and tells the App, which reconnects after the restart', async () => {
  const heard: unknown[] = [];
  const listener = (event: Event) => heard.push((event as CustomEvent).detail);
  window.addEventListener('profile-switched', listener);
  try {
    await activateProfile('live');
    expect(mocks.switchTo).toHaveBeenCalledExactlyOnceWith('live');
    expect(heard).toEqual([{ profile_id: 'live' }]);
  } finally { window.removeEventListener('profile-switched', listener); }
});
it('does not announce a switch that the pedal refused', async () => {
  const listener = vi.fn();
  window.addEventListener('profile-switched', listener);
  mocks.switchTo.mockRejectedValue(new Error('error: not_found'));
  try {
    await expect(activateProfile('live')).rejects.toThrow('not_found');
    expect(listener).not.toHaveBeenCalled();
  } finally { window.removeEventListener('profile-switched', listener); }
});
it('creating a profile does not switch to it: the profile menu adds profiles beside the active one', async () => {
  await createConfiguredProfile('synth', 'Synth', 'generic_midi', '');
  expect(mocks.create).toHaveBeenCalledExactlyOnceWith('synth', 'Synth', 'generic_midi', '');
  expect(mocks.switchTo).not.toHaveBeenCalled();
});
it('derives a valid profile id from the whole name', () => {
  expect(profileIdFromName('Live rig')).toBe('live-rig');
  expect(profileIdFromName('  Kemper / Stage #2 ')).toBe('kemper-stage-2');
  expect(profileIdFromName('Città')).toBe('citt');
  expect(profileIdFromName('')).toBe('');
});
it('keeps the id within the firmware limit without a trailing dash', () => {
  const id = profileIdFromName('A very long profile name for the Sunday service band');
  expect(id.length).toBeLessThanOrEqual(32);
  expect(id).toBe('a-very-long-profile-name-for-the');
  expect(profileIdFromName('abcdefghij abcdefghij abcdefghij x')).toBe('abcdefghij-abcdefghij-abcdefghij');
  expect(profileIdFromName('abcdefghij abcdefghij abcdefghi xyz')).toBe('abcdefghij-abcdefghij-abcdefghi');
});