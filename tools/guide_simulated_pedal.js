// The simulated pedal of the guide's pictures (tools/make_guide_pictures.py).
//
// The editor's Stage preview (editor/vite.stage-preview.config.ts) runs the real App with a shim in
// place of the desktop host. This script is put in the page before the App starts and answers that
// shim as a MIDI Captain with Bosun would: it keeps profiles, patches, settings and the state of a
// Kemper in the page's memory, and changes them when the App asks. Nothing leaves the page: no
// device, no network, no file. __DATA__ is replaced with the pedal's contents by the tool.
(() => {
  if (location.protocol !== 'http:') return;       // the empty page between two views has no pedal
  const D = __DATA__;
  for (const [name, value] of Object.entries(D.storage || {})) {
    if (value === null) localStorage.removeItem(name); else localStorage.setItem(name, value);
  }
  const copy = (value) => JSON.parse(JSON.stringify(value));
  const at = (bank, slot) => bank + '/' + slot;
  const where = (id) => { const [bank, slot] = id.split('/').map(Number); return { bank, slot }; };

  const pedal = window.__guidePedal = {
    commands: [],                         // everything the App asked the pedal, in order
    hostCalls: [],                        // and everything it asked the host
    connected: D.connected === true,
    present: D.present !== false,         // the pedal is plugged in: the host sees it
    hub: D.hub || null,                   // a Raspberry Pi between the App and the pedal, or none
    profiles: copy(D.profiles),
    active: D.active,
    saved: copy(D.patches),               // {profile: {"bank/slot": patch}}
    drafts: {},                           // {"bank/slot": patch}: edited, not saved yet
    devices: copy(D.devices),             // {profile: settings}
    hardware: copy(D.hardware),
    current: { bank: 1, slot: 1 },
    blocks: {}, tuner: 'off', note: 'A', deviance: 8192, bpm: 120,
    morph: null, morphRevision: 1, generation: 1, monitor: false,
  };

  pedal.job = (phase, percent, message, more) => { pedal.usbJob = { ...pedal.usbJob, phase, percent, message, ...(more || {}) }; };

  pedal.push = (message) => {
    window.__stageInbox = [...(window.__stageInbox || []), JSON.stringify(message)];
    if (window.__stageDoorbell) window.__stageDoorbell();
  };
  const later = (message, ms) => setTimeout(() => pedal.push(message), ms === undefined ? 5 : ms);

  const profile = () => pedal.profiles.find((p) => p.id === pedal.active) || null;
  const store = () => pedal.saved[pedal.active] || (pedal.saved[pedal.active] = {});
  const device = () => pedal.devices[pedal.active] || (pedal.devices[pedal.active] = copy(D.defaultDevice));
  const patchAt = (bank, slot) => pedal.drafts[at(bank, slot)] || store()[at(bank, slot)] || null;
  const dirty = () => Object.keys(pedal.drafts).map(where);
  const kemper = () => !!profile() && profile().kind.indexOf('kemper') === 0;

  const inventory = () => [...new Set([...Object.keys(store()), ...Object.keys(pedal.drafts)])]
    .map(where).sort((a, b) => a.bank - b.bank || a.slot - b.slot)
    .map(({ bank, slot }) => {
      const patch = patchAt(bank, slot);
      const entry = { bank, slot, name: patch.name || '', dirty: at(bank, slot) in pedal.drafts };
      if (patch.linked_to && patch.linked_to.length) entry.linked_to = patch.linked_to;
      return entry;
    });

  // What a rig has on when it is loaded: the tool gives it for each rig name.
  const loadRig = () => {
    const patch = patchAt(pedal.current.bank, pedal.current.slot);
    pedal.blocks = copy((D.rigs || {})[patch && patch.name] || {});
    pedal.morph = null;
    pedal.morphRevision += 1;
    pedal.generation += 1;
  };
  loadRig();

  const context = () => {
    const { bank, slot } = pedal.current;
    const patch = patchAt(bank, slot);
    const out = { bank, slot, patch_name: (patch && patch.name) || '' };
    if (!kemper()) return out;
    const wah = pedal.blocks.Wah === 'on';
    Object.assign(out, {
      kemper_mode: 'player', kemper_connected: 'on', kemper_rig_name: (patch && patch.name) || '',
      kemper_rig: (bank - 1) * 5 + slot, kemper_bank: bank, kemper_rig_in_bank: slot, kemper_bpm: pedal.bpm,
      kemper_tuner: pedal.tuner, kemper_generation: pedal.generation,
      expression_mode: wah ? 'WAH' : (device().kemper || {}).wah_pedal_volume === false ? 'OFF' : 'VOL',
      kemper_morph_ready: 'on', kemper_morph_source: pedal.morph === null ? 'unknown' : 'commanded',
      kemper_morph_revision: pedal.morphRevision,
    });
    if (pedal.morph !== null) out.kemper_morph_value = pedal.morph;
    if (pedal.tuner === 'on') Object.assign(out, { kemper_tuner_note: pedal.note, kemper_tuner_deviance: pedal.deviance });
    for (const [block, state] of Object.entries(pedal.blocks)) if (block !== 'Wah') out['kemper_block_' + block] = state;
    return out;
  };
  pedal.context = context;
  pedal.sendContext = () => pedal.push({ type: 'CONTEXT', context: context() });

  const deviceInfo = () => {
    const settings = device();
    const info = {
      type: 'DEVICE_INFO', fw: D.firmware, device: pedal.hardware.name, profile: pedal.active || '',
      current: copy(pedal.current), stage_input: true, screensaver: true, shortcuts: true, boot_logo: 'default',
      reboot_modes: ['normal', 'bootloader'], hardware: copy(pedal.hardware),
    };
    if (settings.bank_count !== undefined) info.bank_count = settings.bank_count;
    if (settings.preset_navigation) info.preset_navigation = copy(settings.preset_navigation);
    return info;
  };

  const switchTo = (bank, slot) => {
    if (!patchAt(bank, slot)) return false;
    pedal.current = { bank, slot };
    loadRig();
    later({ type: 'EVENT', event: 'patch_switched', bank, slot }, 10);
    later({ type: 'CONTEXT', context: context() }, 30);
    return true;
  };
  pedal.switchTo = switchTo;

  // One complete press of a footswitch, as the firmware does it for Stage.
  const press = (name) => {
    const { bank, slot } = pedal.current;
    const patch = patchAt(bank, slot);
    const binding = patch && (patch.bindings || []).find((b) => b.switch === name);
    if (!binding) {
      const target = ((device().preset_navigation || {}).switches || {})[name];
      return target ? switchTo(bank, target) : false;
    }
    pedal.latched = pedal.latched || {};
    let action = 'press';
    if (binding.mode === 'latched') {
      const block = (((binding.actions.toggle_on || {}).messages || []).find((m) => m.type === 'kemper_effect_toggle') || {}).slot;
      const on = block ? pedal.blocks[block] === 'on' : pedal.latched[name] === true;
      action = on ? 'toggle_off' : 'toggle_on';
      pedal.latched[name] = !on;
    }
    for (const message of ((binding.actions[action] || {}).messages || [])) {
      if (message.type === 'kemper_effect_toggle') {
        pedal.blocks[message.slot] = message.value === 'on' || message.value === 'off' ? message.value : action === 'toggle_on' ? 'on' : 'off';
      } else if (message.type === 'kemper_fixed_toggle') {
        pedal.blocks[message.effect] = action === 'toggle_on' ? 'on' : 'off';
      } else if (message.type === 'kemper_tuner') {
        pedal.tuner = message.state === 'off' ? 'off' : pedal.tuner === 'on' ? 'off' : 'on';
      } else if (message.type === 'captain_bank_step') {
        const banks = [...new Set(inventory().map((p) => p.bank))];
        const next = banks[(banks.indexOf(bank) + (message.delta > 0 ? 1 : banks.length - 1)) % banks.length];
        later({ type: 'EVENT', event: 'binding_fired', switch: name, action }, 8);
        return switchTo(next, patchAt(next, slot) ? slot : inventory().find((p) => p.bank === next).slot);
      } else if (message.type === 'captain_patch') {
        switchTo(message.bank, message.slot);
      }
    }
    later({ type: 'EVENT', event: 'binding_fired', switch: name, action }, 8);
    later({ type: 'CONTEXT', context: context() }, 40);
    return true;
  };
  pedal.press = press;

  const announceDirty = () => later({ type: 'EVENT', event: 'dirty_state_changed', patches: dirty() }, 8);
  const scoped = (message) => message.bank !== undefined ? [at(message.bank, message.slot)].filter((id) => id in pedal.drafts) : Object.keys(pedal.drafts);

  const answer = (message) => {
    const hubOnly = { type: 'ERROR', error: 'unknown_type', of: message.type };
    switch (message.type) {
      case 'PING': return { type: 'PONG' };
      case 'GET_DEVICE_INFO': return deviceInfo();
      case 'LIST_PROFILES':
        return { type: 'PROFILE_LIST', active: pedal.active || '', profiles: pedal.profiles.map((p) => ({ ...p, active: p.id === pedal.active })) };
      case 'GET_MANIFEST': return { type: 'MANIFEST', ...copy(D.manifest) };
      case 'LIST_PATCHES': return { type: 'PATCH_LIST', patches: inventory() };
      case 'GET_GLOBAL': {
        const id = message.profile || pedal.active;
        return { type: 'GLOBAL', profile: id, device: copy(pedal.devices[id] || device()) };
      }
      case 'PUT_GLOBAL': pedal.devices[message.profile || pedal.active] = copy(message.device); return { type: 'ACK' };
      case 'GET_DIRTY': return { type: 'DIRTY', patches: dirty() };
      case 'GET_CONTEXT': return { type: 'CONTEXT', context: context() };
      case 'GET_PATCH': {
        const patch = patchAt(message.bank, message.slot);
        return patch ? { type: 'PATCH', active_profile: pedal.active, bank: message.bank, slot: message.slot, patch: copy(patch) }
          : { type: 'ERROR', error: 'not_found', of: 'GET_PATCH' };
      }
      case 'PUT_PATCH': pedal.drafts[at(message.bank, message.slot)] = copy(message.patch); announceDirty(); return { type: 'ACK' };
      case 'PUT_BINDING': {
        const id = at(message.bank, message.slot);
        const patch = copy(patchAt(message.bank, message.slot) || { name: '', bindings: [] });
        patch.bindings = [...(patch.bindings || []).filter((b) => b.switch !== message.binding.switch), copy(message.binding)];
        pedal.drafts[id] = patch;
        announceDirty();
        return { type: 'ACK' };
      }
      case 'SAVE_NOW': {
        const ids = scoped(message);
        for (const id of ids) { store()[id] = pedal.drafts[id]; delete pedal.drafts[id]; }
        later({ type: 'EVENT', event: 'saved', patches: ids.map(where) }, 8);
        announceDirty();
        return { type: 'SAVED', patches: ids.map(where) };
      }
      case 'DISCARD': {
        const ids = scoped(message);
        for (const id of ids) delete pedal.drafts[id];
        later({ type: 'EVENT', event: 'discarded', patches: ids.map(where) }, 8);
        announceDirty();
        return { type: 'ACK' };
      }
      case 'DELETE_PATCH': delete store()[at(message.bank, message.slot)]; delete pedal.drafts[at(message.bank, message.slot)]; return { type: 'ACK' };
      case 'SWITCH_PATCH': return switchTo(message.bank, message.slot) ? { type: 'ACK' } : { type: 'ERROR', error: 'not_found', of: 'SWITCH_PATCH' };
      case 'ACTIVATE_SWITCH': return press(message.switch) ? { type: 'ACK' } : { type: 'ERROR', error: 'not_bound', of: 'ACTIVATE_SWITCH' };
      case 'MORPH_CONTROL':
        if (message.action === 'position') { pedal.morph = Math.round(Number(message.percent) * 127 / 100); } else { pedal.morph = null; }
        pedal.morphRevision += 1;
        return { type: 'ACK' };
      case 'GET_RIG_INFO': {
        const patch = patchAt(pedal.current.bank, pedal.current.slot);
        return kemper() ? { type: 'RIG_INFO', name: (patch && patch.name) || '', rig: (pedal.current.bank - 1) * 5 + pedal.current.slot, color: null, fresh: true }
          : { type: 'ERROR', error: 'no_rig_info', of: 'GET_RIG_INFO' };
      }
      case 'STATS':
        return { type: 'STATS', uptime_ms: 754000, midi_rx_count: 1289, midi_tx_count: 412, midi_tx_failed: 0, queue_overflows: 0,
          unsupported_messages: 0, invalid_messages: 0, protocol_errors: 0, storage_errors: 0, midi_events_dropped: 0, storage_ready: true,
          expression: (device().expression || []).map((jack) => ({ jack: jack.jack, raw: jack.jack === 1 ? 41200 : 300, value: jack.jack === 1 ? 79 : 0,
            armed: jack.jack === 1, present: jack.jack === 1 })) };
      case 'SET_MIDI_MONITOR': pedal.monitor = message.on === true; return { type: 'ACK', on: pedal.monitor };
      case 'GET_SCREENSAVER': return { type: 'SCREENSAVER', active: false };
      case 'CREATE_PROFILE':
        pedal.profiles.push({ id: message.profile_id, name: message.name, kind: message.kind, color: message.color || null });
        pedal.saved[message.profile_id] = {};
        pedal.devices[message.profile_id] = copy(D.defaultDevice);
        return { type: 'ACK' };
      case 'RENAME_PROFILE': (pedal.profiles.find((p) => p.id === message.profile_id) || {}).name = message.name; return { type: 'ACK' };
      case 'DELETE_PROFILE': pedal.profiles = pedal.profiles.filter((p) => p.id !== message.profile_id); return { type: 'ACK' };
      case 'SWITCH_PROFILE':
        pedal.active = message.profile_id; pedal.drafts = {}; pedal.current = { bank: 1, slot: 1 }; loadRig();
        later({ type: 'EVENT', event: 'profile_switched', profile: pedal.active }, 10);
        return { type: 'ACK' };
      case 'HUB_INFO': return pedal.hub ? { type: 'HUB_INFO', ...copy(pedal.hub.info) } : hubOnly;
      case 'HUB_UPDATE_INFO': return pedal.hub ? { type: 'HUB_UPDATE', phase: 'ready', supported: true } : hubOnly;
      case 'HUB_WIFI':
        if (!pedal.hub) return hubOnly;
        if (message.action && message.action !== 'status') Object.assign(pedal.hub.wifi, copy(message), { action: undefined });
        return { type: 'HUB_WIFI', ...copy(pedal.hub.wifi) };
      case 'HUB_BOOT_LOGO': return pedal.hub ? { type: 'HUB_BOOT_LOGO', supported: true, custom: false, early: 'unavailable' } : hubOnly;
      default: return { type: 'ACK' };
    }
  };

  window.__stageCommand = (message) => {
    pedal.commands.push(message);
    if (!pedal.connected) return;
    const reply = answer(message);
    later({ ...reply, id: message.id });
  };

  // The desktop host: the ports it sees, the Raspberry Pis it finds, and what it has bundled.
  window.__stageInvoke = (command, args) => {
    pedal.hostCalls.push(command);
    switch (command) {
      case 'is_connected': return pedal.connected;
      case 'auto_connect':
        if (!pedal.present) return Promise.reject('No Bosun pedal found. Check the USB cable.');
        pedal.connected = true;
        return D.host.port;
      case 'connect': case 'tcp_connect': case 'bt_connect': pedal.connected = true; return null;
      case 'disconnect': pedal.connected = false; return null;
      case 'list_ports': return pedal.present ? [{ name: D.host.port, kind: 'Bosun' }] : [];
      case 'tcp_list_ports': return [];
      case 'discover_hubs': return copy(D.host.hubs || []);
      case 'bt_list_devices': return copy(D.host.bluetooth || []);
      case 'midi_bridge_status': return copy(pedal.bridge || D.host.bridge);
      case 'midi_bridge_start': pedal.bridge = { active: true, kemper_port: D.host.kemper, pedal_port: D.host.captain }; return copy(pedal.bridge);
      case 'midi_bridge_stop': pedal.bridge = { active: false, kemper_port: null, pedal_port: null }; return null;
      // A first installation or an update over USB: the tool moves the job from one phase to the next.
      case 'factory_install_discover': return { devices: copy(D.host.installable || []), version: D.host.release, problem: null };
      case 'factory_install_start': case 'usb_update_start':
        pedal.usbJob = { mode: command === 'factory_install_start' ? 'install' : 'update', id: 'guide-job', phase: 'preflight', percent: 0,
          message: command === 'factory_install_start' ? 'Checking the selected Captain before first installation' : 'Checking the selected Captain and saved configuration',
          port: D.host.port, previous_version: D.firmware, version: D.host.release, backup_path: '', identity: { serial: 'E66138935F6A8C2B', bus: '1', ports: [3] } };
        return copy(pedal.usbJob);
      case 'usb_update_status': return copy(pedal.usbJob || null);
      case 'bundled_update_manifest': return copy(D.host.bundled || null);
      case 'bundled_pi_update': return copy(D.host.piPackage || null);
      case 'detect_pedal': return copy(D.host.detected || { usb_pedal_present: false, bootloader_drive: null, circuitpy_drive: null });
      default: return (D.host.replies || {})[command] === undefined ? null : copy(D.host.replies[command]);
    }
  };
})();
