<script lang="ts">
  import { untrack } from "svelte";
  import { morphButtonBinding, morphPercent, morphValue } from "../lib/morph";
  import {
    ACTION_KEYS_BY_MODE,
    cmd,
    continuousControlTypes,
    debouncedPutBinding,
    defaultMessageFromSchema,
    flattenManifest,
    type Binding,
    type BindingMode,
    type FlattenedSchema,
    type Manifest,
    type MidiMessage,
    type ParamSchema,
    type Patch,
  } from "../lib/protocol";
  import { defaultLedFor } from "../lib/switch-colors";
  import { resolveLinkedPatches, isSlotLocked, retargetOnEnterBank, type LinkConfig } from "../lib/patch-links";
  import PedalMap from "./PedalMap.svelte";
  import ColorField from "./ColorField.svelte";
  import HelpTip from "./HelpTip.svelte";
  import { MODE_HELP } from "../lib/help-text";
  import { listSnippets, saveSnippet, bindingFromSnippet, type Snippet } from "../lib/snippets";
  import { History } from "../lib/undo-stack";
  import { filterManifestForProfile } from "../lib/profile-message-types";
  import { CAPTAIN_10, expressionJacks, missingSwitches, type HardwareLayout } from "../lib/hardware";

  type Props = {
    bank: number;
    slot: number;
    patch: Patch;
    manifest: Manifest;
    activeKind?: string;
    device?: Record<string, unknown> | null;
    /** All patches on the device, used to populate the "Linked to" picker.
     *  Without it we'd have to round-trip to LIST_PATCHES every render. */
    allPatches?: import("../lib/protocol").PatchSummary[];
    /** Global link config (device.patch_link). Drives the auto-propagation
     *  on every edit: every binding write and every patch meta write also
     *  fires the same payload at every resolved linked target. */
    linkConfig?: LinkConfig;
    /** Toggle this slot's column lock (linked across banks). */
    onToggleLock?: (slot: number) => void;
    /** Connected model: its switches and expression jacks. */
    hardware?: HardwareLayout;
  };

  let { bank, slot, patch, manifest, activeKind = "", device = null, allPatches = [], linkConfig, onToggleLock, hardware = CAPTAIN_10 }: Props = $props();

  /** Is this patch's slot column locked across banks? */
  let slotLocked = $derived(isSlotLocked(slot, linkConfig, allPatches));

  /** Resolve link targets at this exact moment. Used by the propagation
   *  helpers below. Recomputed on every call so changes to working.linked_to
   *  / settings / patches list are reflected immediately. */
  function linkTargets(): Array<{ bank: number; slot: number }> {
    return resolveLinkedPatches({ bank, slot }, working, allPatches, linkConfig);
  }

  function propagateBinding(b: Binding) {
    for (const t of linkTargets()) {
      cmd.putBinding(t.bank, t.slot, b);
    }
  }

  function propagatePatch() {
    // Lock-driven propagation: copy this patch's payload onto every patch in
    // the same (locked) slot across banks. structuredClone keeps nested
    // bindings/actions independent so later edits don't bleed in.
    // retargetOnEnterBank fixes the mirrored copy's on_enter to address the
    // target bank (else a bank change loads the right patch but tells the
    // device to go to the source bank).
    for (const t of linkTargets()) {
      const clone = structuredClone($state.snapshot(working) as Patch);
      retargetOnEnterBank(clone, t.bank);
      cmd.putPatch(t.bank, t.slot, clone);
    }
  }

  /** Single entry point for "write the working patch to the firmware".
   *  Always writes the source and propagates to linked targets in the
   *  same call so we can't accidentally land in a state where the
   *  linked patches drift apart from the master.
   *
   *  Also refreshes App.svelte's view of this patch by firing a
   *  GET_PATCH. Without this, App's currentPatch.patch stays at the
   *  pre-edit snapshot - so if the user navigates away and comes back
   *  via the sidebar Editor button (which does NOT go through
   *  openPatchInEditor), PatchEditor remounts on stale data and the
   *  edit (linked_to, name, on_enter, ...) disappears from the UI even
   *  though the firmware has it. The PATCH response that comes back
   *  re-syncs our local working copy via the $effect below. */
  function persistPatch() {
    cmd.putPatch(bank, slot, working);
    propagatePatch();
    cmd.getPatch(bank, slot).catch(() => {});
    snapshotHistory();
  }

  let filteredManifest = $derived(filterManifestForProfile(manifest, activeKind, device));

  // Local mutable working copy. Re-syncs from the upstream `patch` prop
  // whenever App.svelte reassigns currentPatch (i.e. the prop reference
  // changes). The previous version used a `${bank}/${slot}/${name}`
  // string key to decide when to re-sync, which silently skipped the
  // re-sync whenever a PATCH response arrived with the same name as
  // the placeholder seeded by openPatchInEditor - so freshly-saved
  // linked_to (and bindings) were not adopted into `working`, and the
  // editor header showed "0 explicit links" right after a link.
  //
  // Reference equality is the right discriminator: App.svelte always
  // builds a NEW object when it adopts a PATCH response (or seeds a
  // placeholder, or switches to a different patch). User edits live
  // on `working` and never mutate the prop, so a re-sync only fires
  // when the App-level truth was actually refreshed - which is
  // precisely when we want to adopt it.
  let working = $state<Patch>(untrack(() => structuredClone($state.snapshot(patch) as Patch)));
  let lastPatchRef = $state<Patch | null>(null);

  // ---- Undo/redo: whole-patch snapshots, reset only when navigating to a
  // different (bank,slot). Same-patch re-syncs (our own save round-trips) keep
  // the history intact. Purely additive: existing edit handlers are unchanged;
  // they just also push a snapshot, and undo/redo push a restored patch. ----
  const history = new History<Patch>(untrack(() => $state.snapshot(patch) as Patch));
  let lastKey = untrack(() => `${bank}/${slot}`);
  let applyingHistory = false;
  let canUndo = $state(false);
  let canRedo = $state(false);
  function refreshHistoryFlags() { canUndo = history.canUndo(); canRedo = history.canRedo(); }
  function snapshotHistory() {
    if (applyingHistory) return;
    try { history.push($state.snapshot(working) as Patch); refreshHistoryFlags(); } catch { /* ignore */ }
  }
  function applyHistory(state: Patch | null) {
    if (!state) return;
    applyingHistory = true;
    working = structuredClone(state);
    cmd.putPatch(bank, slot, working);
    propagatePatch();
    applyingHistory = false;
    refreshHistoryFlags();
  }
  function undoEdit() { applyHistory(history.undo()); }
  function redoEdit() { applyHistory(history.redo()); }
  function onGlobalKey(e: KeyboardEvent) {
    if (!(e.ctrlKey || e.metaKey)) return;
    const tgt = e.target as HTMLElement | null;
    if (tgt && /^(INPUT|TEXTAREA|SELECT)$/.test(tgt.tagName)) return;  // don't hijack field editing
    const k = e.key.toLowerCase();
    if (k === "z" && !e.shiftKey) { e.preventDefault(); undoEdit(); }
    else if (k === "y" || (k === "z" && e.shiftKey)) { e.preventDefault(); redoEdit(); }
  }

  $effect(() => {
    if (patch !== lastPatchRef) {
      working = structuredClone($state.snapshot(patch) as Patch);
      lastPatchRef = patch;
      const key = `${bank}/${slot}`;
      if (key !== lastKey) {
        history.reset($state.snapshot(working) as Patch);
        refreshHistoryFlags();
        lastKey = key;
      }
    }
  });

  let expanded = $state<Set<string>>(new Set());
  let allTypes = $derived<FlattenedSchema[]>(flattenManifest(filteredManifest));
  let availableTypesByName = $derived<Record<string, FlattenedSchema>>(
    Object.fromEntries(allTypes.map(t => [t.type, t]))
  );
  // Retain schemas for saved messages from another/older profile. Filtering
  // changes the available choices, never the saved value or its parameters.
  let typesByName = $derived<Record<string, FlattenedSchema>>(
    { ...Object.fromEntries(flattenManifest(manifest).map(t => [t.type, t])), ...availableTypesByName }
  );
  function savedTypeLabel(type: string): string {
    const schema = typesByName[type];
    return schema ? `${schema.source} · ${schema.label} (saved)` : `${type} (saved)`;
  }

  function toggle(sw: string) {
    // Expansion is purely a UI affordance: no binding is created just by
    // looking at a switch. The body renders an empty state with a
    // "Create binding" button for unbound switches; binding actually
    // appears (and the LED lights) only when the user opts in.
    const next = new Set(expanded);
    if (next.has(sw)) next.delete(sw); else next.add(sw);
    expanded = next;
  }

  function createBinding(sw: string) {
    if (working.bindings.find(b => b.switch === sw)) return;
    working.bindings.push({
      switch: sw,
      mode: "tap",
      label: "",
      // Per-switch default color so the LED is visible from the start
      // (and stays the same color across patches when that switch is
      // used). User can override via the LED color picker.
      led: { on: defaultLedFor(sw) },
      actions: { press: { messages: [] } },
    });
    persistPatch();
  }

  function createMorphBinding(sw: string) {
    if (working.bindings.some(b => b.switch === sw)) return;
    const channel = Number(device?.midi_channel ?? 1);
    working.bindings.push(morphButtonBinding(sw,
      Number.isInteger(channel) && channel >= 1 && channel <= 16 ? channel : 1));
    persistPatch();
  }

  function paramNumber(msg: MidiMessage, name: string, param: ParamSchema, value: number): unknown {
    return msg.type === "kemper_morph" && name === "value" ? morphValue(value) : coerce(param, value);
  }

  function unbind(sw: string) {
    const idx = working.bindings.findIndex(b => b.switch === sw);
    if (idx < 0) return;
    working.bindings.splice(idx, 1);
    persistPatch();
  }

  function bindingFor(sw: string): Binding | null {
    return working.bindings.find(b => b.switch === sw) ?? null;
  }

  function commit(b: Binding, debounceKey?: string) {
    if (debounceKey) debouncedPutBinding(bank, slot, b, debounceKey);
    else cmd.putBinding(bank, slot, b);
    if (!debounceKey) snapshotHistory();   // structural edits only (not per-keystroke)
    // Auto-propagation: every binding edit also lands on every linked
    // target. We don't debounce the propagation itself - the editor
    // already debounces the source write for keystrokes, and by the
    // time commit() runs we're past that. For each target the firmware
    // does a put_binding (no reboot, just disk + LED refresh).
    propagateBinding(b);
  }

  function changeMode(b: Binding, mode: BindingMode) {
    b.mode = mode;
    for (const key of ACTION_KEYS_BY_MODE[mode]) {
      if (!b.actions[key]) b.actions[key] = { messages: [] };
    }
    commit(b);
  }

  function addMessage(b: Binding, actionKey: string, msgType: string) {
    const schema = availableTypesByName[msgType];
    if (!schema) return;
    if (!b.actions[actionKey]) b.actions[actionKey] = { messages: [] };
    b.actions[actionKey].messages.push(defaultMessageFromSchema(msgType, schema));
    commit(b);
  }

  function removeMessage(b: Binding, actionKey: string, idx: number) {
    b.actions[actionKey]?.messages.splice(idx, 1);
    commit(b);
  }

  function changeMessageType(b: Binding, actionKey: string, idx: number, newType: string) {
    const schema = availableTypesByName[newType];
    if (!schema) return;
    b.actions[actionKey].messages[idx] = defaultMessageFromSchema(newType, schema);
    commit(b);
  }

  /** Hide a param if its `if` condition isn't satisfied by sibling values. */
  function paramVisible(param: ParamSchema, msg: MidiMessage): boolean {
    if (!param.if) return true;
    for (const [k, v] of Object.entries(param.if)) {
      if (msg[k] !== v) return false;
    }
    return true;
  }

  /** Coerce input string values back to the schema's type. */
  function coerce(param: ParamSchema, raw: string | number | boolean): unknown {
    if (param.type === "int")  return typeof raw === "number" ? raw : parseInt(String(raw), 10) || 0;
    if (param.type === "bool") return Boolean(raw);
    if (param.type === "enum" && param.values && typeof param.values[0] === "number") {
      return typeof raw === "number" ? raw : parseInt(String(raw), 10);
    }
    return raw;
  }

  // ---------- on_enter (patch-load macro) ----------

  function ensureOnEnter() {
    if (!working.on_enter) working.on_enter = { messages: [] };
    return working.on_enter;
  }

  function addOnEnterMessage(msgType: string) {
    const schema = availableTypesByName[msgType];
    if (!schema) return;
    ensureOnEnter().messages.push(defaultMessageFromSchema(msgType, schema));
    persistPatch();
  }

  function removeOnEnterMessage(idx: number) {
    if (!working.on_enter) return;
    working.on_enter.messages.splice(idx, 1);
    persistPatch();
  }

  function changeOnEnterMessageType(idx: number, newType: string) {
    const schema = availableTypesByName[newType];
    if (!schema) return;
    ensureOnEnter().messages[idx] = defaultMessageFromSchema(newType, schema);
    persistPatch();
  }

  let onEnterExpanded = $state(false);

  // ---------- on_exit (patch-leave macro) ----------
  // Symmetric to on_enter: messages that fire when the user leaves this patch.

  function ensureOnExit() {
    if (!working.on_exit) working.on_exit = { messages: [] };
    return working.on_exit;
  }

  function addOnExitMessage(msgType: string) {
    const schema = availableTypesByName[msgType];
    if (!schema) return;
    ensureOnExit().messages.push(defaultMessageFromSchema(msgType, schema));
    persistPatch();
  }

  function removeOnExitMessage(idx: number) {
    if (!working.on_exit) return;
    working.on_exit.messages.splice(idx, 1);
    persistPatch();
  }

  function changeOnExitMessageType(idx: number, newType: string) {
    const schema = availableTypesByName[newType];
    if (!schema) return;
    ensureOnExit().messages[idx] = defaultMessageFromSchema(newType, schema);
    persistPatch();
  }

  let onExitExpanded = $state(false);

  // ---------- per-patch expression override ----------
  // A patch may optionally retarget an expression jack (which MIDI message it
  // sends) for the time it is active. Calibration and curve stay device-wide
  // (physical to the jack, edited in Settings). The override list is persisted
  // on the patch under `expression`, one entry per overridden jack:
  //   { jack: 1|2, message: {..template..}, invert?: bool }
  // The firmware merges it over device.expression on patch load. A jack with no
  // entry keeps the device-wide target.
  type ExpressionOverride = { jack: number; message: MidiMessage; invert?: boolean };
  // The pedal's physical jacks (10-switch: GP27/GP28 => EXP 1/EXP 2; the
  // Mini 6 has none), plus any jack this patch overrides that the pedal lacks
  // (copied from another model) so it stays visible and removable.
  let expJacks = $derived([...new Set([...expressionJacks(hardware), ...expList().map(o => o.jack)])]
    .sort((a, b) => a - b));

  // Working patch typed with the optional expression field (not on the shared
  // Patch type, which the editor core can't edit here). Read/written via casts.
  let expressionExpanded = $state(false);
  let expTypes = $derived(continuousControlTypes(filteredManifest));

  function expList(): ExpressionOverride[] {
    const w = working as Patch & { expression?: ExpressionOverride[] };
    return Array.isArray(w.expression) ? w.expression : [];
  }
  function overrideFor(jack: number): ExpressionOverride | null {
    return expList().find(o => o.jack === jack) ?? null;
  }
  function setExpList(next: ExpressionOverride[]) {
    const w = working as Patch & { expression?: ExpressionOverride[] };
    if (next.length === 0) delete w.expression;
    else w.expression = next;
  }

  /** Default target when a jack override is first enabled: a plain CC 11 on
   * channel 1 (the classic expression-pedal assignment). */
  function defaultExpMessage(): MidiMessage {
    return { type: "cc", channel: 1, cc: 11, value: 0 };
  }

  function toggleExpOverride(jack: number, on: boolean) {
    const rest = expList().filter(o => o.jack !== jack);
    if (on) {
      const existing = overrideFor(jack);
      rest.push(existing ?? { jack, message: defaultExpMessage() });
      // Keep the list ordered by jack for a stable UI/JSON.
      rest.sort((a, b) => a.jack - b.jack);
    }
    setExpList(rest);
    persistPatch();
  }

  function expMessage(jack: number): MidiMessage {
    const o = overrideFor(jack);
    if (!o) return defaultExpMessage();
    if (!o.message) o.message = defaultExpMessage();
    return o.message;
  }

  function changeExpType(jack: number, newType: string) {
    if (!expTypes.some(t => t.type === newType)) return;
    const o = overrideFor(jack);
    if (!o) return;
    if (newType === "cc") {
      o.message = defaultExpMessage();
    } else {
      const schema = availableTypesByName[newType];
      o.message = schema ? defaultMessageFromSchema(newType, schema) : { type: newType, value: 0 };
    }
    persistPatch();
  }

  function setExpInvert(jack: number, invert: boolean) {
    const o = overrideFor(jack);
    if (!o) return;
    o.invert = invert;
    persistPatch();
  }

  // How many OTHER banks this (locked) slot links to. Drives the editor's
  // "edits propagate to N" hint and the page-header Save/Discard counts.
  let implicitCount = $derived.by<number>(() => {
    if (!isSlotLocked(slot, linkConfig, allPatches)) return 0;
    return allPatches.filter(p => p.slot === slot && p.bank !== bank).length;
  });

  // When the patch name (or color) changes, also refresh the patches list
  // so the Patches tab shows the new name without a manual click. Debounced
  // because the name is updated on every keystroke.
  let _listRefreshDebounce: ReturnType<typeof setTimeout> | null = null;
  function patchMetaChanged() {
    persistPatch();
    if (_listRefreshDebounce) clearTimeout(_listRefreshDebounce);
    _listRefreshDebounce = setTimeout(() => {
      cmd.listPatches();
      _listRefreshDebounce = null;
    }, 400);
  }

  // Bindings for switches this pedal lacks (a patch copied from another
  // model). The firmware keeps and ignores them; list them so they can be removed.
  let orphanSwitches = $derived(missingSwitches(hardware, working.bindings.map(b => b.switch)));

  function summarize(b: Binding): string {
    return `${b.mode}${b.auto_momentary === false ? " (no auto-mom)" : ""}`;
  }

  const MODES: BindingMode[] = ["tap","latched","momentary","long_press_alt","double_tap"];

  // ---- Pedal map: a schematic view of the pedal's switches.
  // Clicking a switch selects + expands its row. ----
  let selectedSwitch = $state<string | null>(null);
  function selectSwitch(sw: string) {
    selectedSwitch = sw;
    const next = new Set(expanded); next.add(sw); expanded = next;
    queueMicrotask(() => {
      try { document.getElementById(`swrow-${sw}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" }); } catch { /* ignore */ }
    });
  }

  // ---- Snippets: save a configured switch and reuse it on any switch/patch. ----
  let snippets = $state<Snippet[]>(listSnippets());
  function refreshSnippets() { snippets = listSnippets(); }
  function saveSwitchAsSnippet(b: Binding) {
    const name = (b.label && b.label.trim()) || `Switch ${b.switch}`;
    try {
      saveSnippet(name, $state.snapshot(b) as Binding);
      refreshSnippets();
      window.dispatchEvent(new CustomEvent("bosun-toast", { detail: { level: "ok", message: `Saved snippet "${name}"` } }));
    } catch { /* ignore */ }
  }
  function pasteSnippet(sw: string, id: string) {
    const s = snippets.find(x => x.id === id);
    if (!s) return;
    const nb = bindingFromSnippet(s, sw);
    const idx = working.bindings.findIndex(b => b.switch === sw);
    if (idx >= 0) working.bindings[idx] = nb; else working.bindings.push(nb);
    persistPatch();
    const next = new Set(expanded); next.add(sw); expanded = next;
  }
</script>

<svelte:window onkeydown={onGlobalKey} />

<section class="patch">
  <div class="editor-toolbar">
    <div class="undoredo">
      <button type="button" onclick={undoEdit} disabled={!canUndo} title="Undo (Ctrl+Z)">↶ Undo</button>
      <button type="button" onclick={redoEdit} disabled={!canRedo} title="Redo (Ctrl+Y)">↷ Redo</button>
    </div>
  </div>

  <section class="pedalmap-wrap">
    <div class="pmhead">
      <span class="pmtitle">Pedal map</span>
    </div>
    <PedalMap bindings={working.bindings} {hardware} selected={selectedSwitch}
              onSelect={selectSwitch} />
  </section>

  <header class="patchhead">
    <label class="patchname">
      Patch name
      <input bind:value={working.name}
             oninput={patchMetaChanged} />
    </label>
    <label class="patchcolor" title="Color shown on the pedal's screen (TFT) for this patch">
      Screen color
      <!-- One-way value with a writeback, as for the LED colors below. A patch
           without a color of its own (the placeholder App seeds while a patch
           loads, or an older patch) must not get one just by being shown, and
           Svelte refuses `bind:` with an undefined value on a prop that has a
           fallback (props_invalid_value in development builds). -->
      <ColorField value={working.tft_color ?? "#ffffff"}
                  onchange={(hex) => { working.tft_color = hex; patchMetaChanged(); }} />
    </label>
  </header>

  <!-- on_enter macro: messages that fire automatically when this patch loads -->
  <section class="on-enter">
    <button class="onhead" onclick={() => onEnterExpanded = !onEnterExpanded}>
      <span class="chevron">{onEnterExpanded ? "▾" : "▸"}</span>
      <span class="title">On enter</span>
      <span class="hint">{working.on_enter?.messages?.length ?? 0} message{(working.on_enter?.messages?.length ?? 0) === 1 ? "" : "s"} fire when this patch loads</span>
    </button>
    {#if onEnterExpanded}
      <div class="onbody">
        {#each (working.on_enter?.messages ?? []) as msg, mi}
          <div class="msg">
            <select value={msg.type}
                    onchange={(e) => changeOnEnterMessageType(mi, (e.target as HTMLSelectElement).value)}>
              {#if !availableTypesByName[msg.type]}
                <option value={msg.type} disabled>{savedTypeLabel(msg.type)}</option>
              {/if}
              {#each allTypes as t}
                <option value={t.type}>{t.source} · {t.label}</option>
              {/each}
            </select>
            {#if typesByName[msg.type]}
              {#each Object.entries(typesByName[msg.type].params) as [pname, param]}
                {#if paramVisible(param, msg)}
                  <label class="param">
                    <span>{msg.type === "kemper_morph" && pname === "value" ? "Position (%)" : (param.label ?? pname)}</span>
                    {#if param.type === "int"}
                      <input type="number" min={param.min} max={msg.type === "kemper_morph" && pname === "value" ? 100 : param.max}
                             value={msg.type === "kemper_morph" && pname === "value" ? morphPercent(Number(msg[pname])) : msg[pname] as number}
                             oninput={(e) => {
                               msg[pname] = paramNumber(msg, pname, param, (e.target as HTMLInputElement).valueAsNumber);
                               persistPatch();
                             }} />
                    {:else if param.type === "enum"}
                      <select value={String(msg[pname])}
                              onchange={(e) => {
                                msg[pname] = coerce(param, (e.target as HTMLSelectElement).value);
                                persistPatch();
                              }}>
                        {#each param.values ?? [] as v}
                          <option value={String(v)}>{msg.type === "kemper_morph_trigger" && pname === "state" ? (v === "on" ? "Press" : "Release") : v}</option>
                        {/each}
                      </select>
                    {:else if param.type === "bool"}
                      <input type="checkbox"
                             checked={Boolean(msg[pname])}
                             onchange={(e) => {
                               msg[pname] = (e.target as HTMLInputElement).checked;
                               persistPatch();
                             }} />
                    {:else}
                      <input value={String(msg[pname] ?? "")}
                             oninput={(e) => {
                               msg[pname] = (e.target as HTMLInputElement).value;
                               persistPatch();
                             }} />
                    {/if}
                  </label>
                {/if}
              {/each}
            {/if}
            <button class="rm" onclick={() => removeOnEnterMessage(mi)} title="Remove">×</button>
          </div>
        {/each}
        <div class="addmsg">
          <select id="oe-add">
            {#each allTypes as t}
              <option value={t.type}>{t.source} · {t.label}</option>
            {/each}
          </select>
          <button onclick={(e) => {
            const sel = (e.currentTarget as HTMLElement).previousElementSibling as HTMLSelectElement;
            addOnEnterMessage(sel.value);
          }}>+ add message</button>
        </div>
      </div>
    {/if}
  </section>

  <!-- on_exit macro: messages that fire automatically when this patch is left -->
  <section class="on-enter">
    <button class="onhead" onclick={() => onExitExpanded = !onExitExpanded}>
      <span class="chevron">{onExitExpanded ? "▾" : "▸"}</span>
      <span class="title">On exit</span>
      <span class="hint">{working.on_exit?.messages?.length ?? 0} message{(working.on_exit?.messages?.length ?? 0) === 1 ? "" : "s"} fire when this patch is left</span>
    </button>
    {#if onExitExpanded}
      <div class="onbody">
        {#each (working.on_exit?.messages ?? []) as msg, mi}
          <div class="msg">
            <select value={msg.type}
                    onchange={(e) => changeOnExitMessageType(mi, (e.target as HTMLSelectElement).value)}>
              {#if !availableTypesByName[msg.type]}
                <option value={msg.type} disabled>{savedTypeLabel(msg.type)}</option>
              {/if}
              {#each allTypes as t}
                <option value={t.type}>{t.source} · {t.label}</option>
              {/each}
            </select>
            {#if typesByName[msg.type]}
              {#each Object.entries(typesByName[msg.type].params) as [pname, param]}
                {#if paramVisible(param, msg)}
                  <label class="param">
                    <span>{msg.type === "kemper_morph" && pname === "value" ? "Position (%)" : (param.label ?? pname)}</span>
                    {#if param.type === "int"}
                      <input type="number" min={param.min} max={msg.type === "kemper_morph" && pname === "value" ? 100 : param.max}
                             value={msg.type === "kemper_morph" && pname === "value" ? morphPercent(Number(msg[pname])) : msg[pname] as number}
                             oninput={(e) => {
                               msg[pname] = paramNumber(msg, pname, param, (e.target as HTMLInputElement).valueAsNumber);
                               persistPatch();
                             }} />
                    {:else if param.type === "enum"}
                      <select value={String(msg[pname])}
                              onchange={(e) => {
                                msg[pname] = coerce(param, (e.target as HTMLSelectElement).value);
                                persistPatch();
                              }}>
                        {#each param.values ?? [] as v}
                          <option value={String(v)}>{msg.type === "kemper_morph_trigger" && pname === "state" ? (v === "on" ? "Press" : "Release") : v}</option>
                        {/each}
                      </select>
                    {:else if param.type === "bool"}
                      <input type="checkbox"
                             checked={Boolean(msg[pname])}
                             onchange={(e) => {
                               msg[pname] = (e.target as HTMLInputElement).checked;
                               persistPatch();
                             }} />
                    {:else}
                      <input value={String(msg[pname] ?? "")}
                             oninput={(e) => {
                               msg[pname] = (e.target as HTMLInputElement).value;
                               persistPatch();
                             }} />
                    {/if}
                  </label>
                {/if}
              {/each}
            {/if}
            <button class="rm" onclick={() => removeOnExitMessage(mi)} title="Remove">×</button>
          </div>
        {/each}
        <div class="addmsg">
          <select id="ox-add">
            {#each allTypes as t}
              <option value={t.type}>{t.source} · {t.label}</option>
            {/each}
          </select>
          <button onclick={(e) => {
            const sel = (e.currentTarget as HTMLElement).previousElementSibling as HTMLSelectElement;
            addOnExitMessage(sel.value);
          }}>+ add message</button>
        </div>
      </div>
    {/if}
  </section>

  <!-- Per-patch expression override: retarget an EXP jack while this patch is
       active. Calibration/curve stay device-wide (Settings). Hidden on a
       pedal without jacks unless this patch carries an override for one. -->
  {#if expJacks.length > 0}
  <section class="on-enter">
    <button class="onhead" onclick={() => expressionExpanded = !expressionExpanded}>
      <span class="chevron">{expressionExpanded ? "▾" : "▸"}</span>
      <span class="title">Expression</span>
      <span class="hint">
        {#if expList().length === 0}
          jacks use the device-wide target
        {:else}
          {expList().length} jack{expList().length === 1 ? "" : "s"} retargeted for this patch
        {/if}
      </span>
    </button>
    {#if expressionExpanded}
      <div class="onbody">
        <p class="exphelp">
          Override which MIDI message a pedal jack sends while this patch is
          active. Calibration and curve stay device-wide - set them in Settings.
        </p>
        {#each expJacks as jack}
          {@const ov = overrideFor(jack)}
          {@const present = jack <= hardware.expression_jacks}
          <div class="expjack">
            <label class="expover">
              <input type="checkbox" checked={!!ov}
                     onchange={(e) => toggleExpOverride(jack, (e.target as HTMLInputElement).checked)} />
              <span class="expjackname">EXP {jack}</span>
              {#if present}
                override the target for this patch
              {:else}
                not on this pedal - untick to remove the override
              {/if}
            </label>
            {#if ov}
              {@const msg = expMessage(jack)}
              <div class="msg">
                <select value={msg.type}
                        onchange={(e) => changeExpType(jack, (e.target as HTMLSelectElement).value)}>
                  {#if !expTypes.some(t => t.type === msg.type)}
                    <option value={msg.type} disabled>{savedTypeLabel(msg.type)}</option>
                  {/if}
                  {#each expTypes as t}
                    <option value={t.type}>{t.label}</option>
                  {/each}
                </select>
                {#if typesByName[msg.type]}
                  {#each Object.entries(typesByName[msg.type].params) as [pname, param]}
                    {#if pname !== "value" && paramVisible(param, msg)}
                      <label class="param">
                        <span>{msg.type === "kemper_morph" && pname === "value" ? "Position (%)" : (param.label ?? pname)}</span>
                        {#if param.type === "int"}
                          <input type="number" min={param.min} max={msg.type === "kemper_morph" && pname === "value" ? 100 : param.max}
                                 value={msg.type === "kemper_morph" && pname === "value" ? morphPercent(Number(msg[pname])) : msg[pname] as number}
                                 oninput={(e) => {
                                   msg[pname] = paramNumber(msg, pname, param, (e.target as HTMLInputElement).valueAsNumber);
                                   persistPatch();
                                 }} />
                        {:else if param.type === "enum"}
                          <select value={String(msg[pname])}
                                  onchange={(e) => {
                                    msg[pname] = coerce(param, (e.target as HTMLSelectElement).value);
                                    persistPatch();
                                  }}>
                            {#each param.values ?? [] as v}
                              <option value={String(v)}>{msg.type === "kemper_morph_trigger" && pname === "state" ? (v === "on" ? "Press" : "Release") : v}</option>
                            {/each}
                          </select>
                        {:else if param.type === "bool"}
                          <input type="checkbox"
                                 checked={Boolean(msg[pname])}
                                 onchange={(e) => {
                                   msg[pname] = (e.target as HTMLInputElement).checked;
                                   persistPatch();
                                 }} />
                        {:else}
                          <input value={String(msg[pname] ?? "")}
                                 oninput={(e) => {
                                   msg[pname] = (e.target as HTMLInputElement).value;
                                   persistPatch();
                                 }} />
                        {/if}
                      </label>
                    {/if}
                  {/each}
                {/if}
                <label class="param inv">
                  <span>invert</span>
                  <input type="checkbox" checked={ov.invert === true}
                         onchange={(e) => setExpInvert(jack, (e.target as HTMLInputElement).checked)} />
                </label>
              </div>
            {/if}
          </div>
        {/each}
      </div>
    {/if}
  </section>
  {/if}

  <!-- Cross-bank lock. When closed, this switch is linked across every bank:
       editing this patch propagates to the same slot in all banks. Same
       padlock as the Patches grid column header. -->
  <section class="links">
    <div class="lockrow">
      <button class="lockbtn" class:locked={slotLocked}
              onclick={() => onToggleLock?.(slot)}
              aria-pressed={slotLocked}
              title={slotLocked
                ? "Locked across banks - edits propagate to this slot in every bank. Click to unlock."
                : "Lock across banks so edits propagate to this slot in every bank."}>
        <svg class="lockicon" viewBox="0 0 24 24" aria-hidden="true">
          <rect x="5" y="11" width="14" height="9" rx="2" />
          {#if slotLocked}<path d="M8 11 V8 a4 4 0 0 1 8 0 V11" />{:else}<path d="M8 11 V8 a4 4 0 0 1 8 0" />{/if}
        </svg>
        <span>{slotLocked ? "Locked across banks" : "Lock across banks"}</span>
      </button>
      {#if slotLocked && implicitCount > 0}
        <span class="hint small">edits propagate to {implicitCount} other bank{implicitCount === 1 ? "" : "s"}</span>
      {/if}
    </div>
  </section>

  <ul class="bindings">
    {#each hardware.switches as sw}
      {@const b = bindingFor(sw)}
      <li id={`swrow-${sw}`} class:expanded={expanded.has(sw)} class:selected={selectedSwitch === sw}>
        <button class="bindinghead" onclick={() => toggle(sw)}>
          <span class="sw">{sw}</span>
          {#if b}
            <span class="mode">{summarize(b)}</span>
            <span class="label">{b.label ?? ""}</span>
            <span class="swatch" style:background={b.led?.on ?? "#000"}></span>
            {#if b.mode === "latched"}
              <span class="swatch off" style:background={b.led?.off ?? "#000"}></span>
            {/if}
          {:else}
            <span class="empty">unbound</span>
          {/if}
          <span class="chevron">{expanded.has(sw) ? "▾" : "▸"}</span>
        </button>

        {#if expanded.has(sw) && !b}
          <div class="bindingbody emptybody">
            {#if snippets.length > 0}
              <select class="paste-select" title="Apply a saved snippet to this switch"
                      onchange={(e) => {
                        const el = e.target as HTMLSelectElement;
                        if (el.value) { pasteSnippet(sw, el.value); el.value = ""; }
                      }}>
                <option value="">Paste snippet…</option>
                {#each snippets as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
              </select>
            {/if}
            <button onclick={() => createBinding(sw)}>+ Create binding</button>
            {#if availableTypesByName.kemper_morph_trigger}
              <button onclick={() => createMorphBinding(sw)}>+ Morph Button</button>
            {/if}
          </div>
        {/if}
        {#if expanded.has(sw) && b}
          <div class="bindingbody">
            <div class="row">
              <label>
                <span class="lbl-with-help">Mode <HelpTip text={MODE_HELP[b.mode]} label="About this switch mode" /></span>
                <select bind:value={b.mode}
                        onchange={() => changeMode(b, b.mode)}>
                  {#each MODES as m}<option value={m}>{m}</option>{/each}
                </select>
              </label>
              <label>
                Label
                <input bind:value={b.label}
                       oninput={() => commit(b, `lbl.${bank}.${slot}.${sw}`)} />
              </label>
              <label>
                LED on
                <ColorField value={b.led?.on ?? "#000000"}
                       onchange={(hex) => {
                         if (!b.led) b.led = { on: "#000000" };
                         b.led.on = hex;
                         commit(b);
                       }} />
              </label>
              {#if b.mode === "latched"}
                <label>
                  LED off
                  <ColorField value={b.led?.off ?? "#000000"}
                         onchange={(hex) => {
                           // One-way binding + onchange-only writeback so
                           // that merely rendering the row doesn't push
                           // a default "#000000" into b.led.off. Without
                           // this, a two-way bind reads back the color
                           // input's default and the latched-off LED
                           // renders BLACK instead of the dim fallback
                           // derived from led.on.
                           if (!b.led) b.led = { on: "#000000" };
                           b.led.off = hex;
                           commit(b);
                         }} />
                </label>
                <label class="toggle">
                  <input type="checkbox"
                         checked={b.auto_momentary !== false}
                         onchange={(e) => { b.auto_momentary = (e.target as HTMLInputElement).checked; commit(b); }} />
                  auto-momentary on hold
                </label>
                {#if b.auto_momentary !== false}
                  <label title="Shown on the TFT (via the 'Held effect' screen field) only while this switch is held past the auto-momentary threshold. Empty = nothing shown.">
                    Hold text (TFT)
                    <input value={b.hold_text ?? ""}
                           placeholder="e.g. BOOST"
                           onchange={(e) => { b.hold_text = (e.target as HTMLInputElement).value; commit(b); }} />
                  </label>
                {/if}
              {/if}
            </div>

            {#if Object.values(b.actions).some(action => action.messages.some(msg => msg.type === "kemper_morph_trigger"))}
              <p>Morph Button: pair Press with Release. The Kemper rig controls rise/fall timing and momentary behaviour; the switch LED indicates the button action, not confirmed Morph state.</p>
            {/if}
            {#each ACTION_KEYS_BY_MODE[b.mode] as actionKey}
              <fieldset class="action">
                <legend>{actionKey}</legend>
                {#each (b.actions[actionKey]?.messages ?? []) as msg, mi}
                  <div class="msg">
                    <select value={msg.type}
                            onchange={(e) => changeMessageType(b, actionKey, mi, (e.target as HTMLSelectElement).value)}>
                      {#if !availableTypesByName[msg.type]}
                        <option value={msg.type} disabled>{savedTypeLabel(msg.type)}</option>
                      {/if}
                      {#each allTypes as t}
                        <option value={t.type}>{t.source} · {t.label}</option>
                      {/each}
                    </select>
                    {#if typesByName[msg.type]}
                      {#each Object.entries(typesByName[msg.type].params) as [pname, param]}
                        {#if paramVisible(param, msg)}
                          <label class="param">
                            <span>{msg.type === "kemper_morph" && pname === "value" ? "Position (%)" : (param.label ?? pname)}</span>
                            {#if param.type === "int"}
                              <input type="number" min={param.min} max={msg.type === "kemper_morph" && pname === "value" ? 100 : param.max}
                                     value={msg.type === "kemper_morph" && pname === "value" ? morphPercent(Number(msg[pname])) : msg[pname] as number}
                                     oninput={(e) => {
                                       msg[pname] = paramNumber(msg, pname, param, (e.target as HTMLInputElement).valueAsNumber);
                                       commit(b, `m.${bank}.${slot}.${sw}.${actionKey}.${mi}.${pname}`);
                                     }} />
                            {:else if param.type === "enum"}
                              <select value={String(msg[pname])}
                                      onchange={(e) => {
                                        msg[pname] = coerce(param, (e.target as HTMLSelectElement).value);
                                        commit(b);
                                      }}>
                                {#each param.values ?? [] as v}
                                  <option value={String(v)}>{msg.type === "kemper_morph_trigger" && pname === "state" ? (v === "on" ? "Press" : "Release") : v}</option>
                                {/each}
                              </select>
                            {:else if param.type === "bool"}
                              <input type="checkbox"
                                     checked={Boolean(msg[pname])}
                                     onchange={(e) => {
                                       msg[pname] = (e.target as HTMLInputElement).checked;
                                       commit(b);
                                     }} />
                            {:else}
                              <input value={String(msg[pname] ?? "")}
                                     oninput={(e) => {
                                       msg[pname] = (e.target as HTMLInputElement).value;
                                       commit(b, `m.${bank}.${slot}.${sw}.${actionKey}.${mi}.${pname}`);
                                     }} />
                            {/if}
                          </label>
                        {/if}
                      {/each}
                    {/if}
                    <button class="rm" onclick={() => removeMessage(b, actionKey, mi)} title="Remove message">×</button>
                  </div>
                {/each}
                <div class="addmsg">
                  <select id={`add-${sw}-${actionKey}`}>
                    {#each allTypes as t}
                      <option value={t.type}>{t.source} · {t.label}</option>
                    {/each}
                  </select>
                  <button onclick={(e) => {
                    const sel = (e.currentTarget as HTMLElement).previousElementSibling as HTMLSelectElement;
                    addMessage(b, actionKey, sel.value);
                  }}>+ add message</button>
                </div>
              </fieldset>
            {/each}

            <div class="bindingfoot">
              <button class="snippet-save"
                      onclick={() => saveSwitchAsSnippet(b)}
                      title="Save this switch's configuration to your snippet library for reuse on other switches or patches">
                Save as snippet
              </button>
              <button class="unbind"
                      onclick={() => unbind(sw)}
                      title="Remove this binding entirely. The LED turns off and the switch becomes inert until you create a new binding.">
                Unbind switch {sw}
              </button>
            </div>
          </div>
        {/if}
      </li>
    {/each}
  </ul>

  {#if orphanSwitches.length > 0}
    <section class="orphans" aria-label="Bindings for switches this pedal does not have">
      <p class="orphans__title">Not on this pedal</p>
      <p class="orphans__hint">
        The {hardware.name} has no switch {orphanSwitches.join(", ")}. These
        bindings were copied from another pedal: they are kept but never fire here.
      </p>
      <ul>
        {#each orphanSwitches as sw (sw)}
          {@const b = bindingFor(sw)}
          <li class="orphan">
            <span class="sw">{sw}</span>
            <span class="label">{b?.label ?? ""}</span>
            <button class="unbind" onclick={() => unbind(sw)}>Remove switch {sw} binding</button>
          </li>
        {/each}
      </ul>
    </section>
  {/if}
</section>

<style>
  .patch { background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; padding: 0.75rem; }
  .patchhead { display: flex; gap: 1rem; align-items: end; margin-bottom: 0.75rem; }
  .patchhead label { display: flex; flex-direction: column; gap: 0.25rem; font-size: 0.75rem; color: var(--text-muted); }
  .patchhead input { background: var(--bg); color: var(--text); border: 1px solid var(--border-strong); padding: 0.3rem 0.5rem; border-radius: 4px; }
  .on-enter, .links { background: var(--bg-hover); border-radius: 4px; margin-bottom: 0.6rem; }
  .lockrow { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; padding: 0.5rem 0.6rem; }
  .lockbtn {
    display: inline-flex; align-items: center; gap: 0.4rem;
    background: var(--bg-card); border: 1px solid var(--border);
    border-radius: 999px; padding: 0.3rem 0.7rem; cursor: pointer;
    color: var(--text-muted); font-size: 0.78rem; font-family: inherit;
    transition: border-color 0.12s ease, color 0.12s ease;
  }
  .lockbtn:hover { border-color: var(--border-strong); color: var(--text); }
  .lockbtn.locked { border-color: var(--accent-border); color: var(--accent); background: var(--accent-bg); }
  .lockicon { width: 14px; height: 14px; display: block; }
  .lockicon rect, .lockicon path {
    fill: none; stroke: currentColor; stroke-width: 1.7;
    stroke-linecap: round; stroke-linejoin: round;
  }
  .lockbtn.locked .lockicon rect { fill: var(--accent); }
  .onhead {
    display: flex; align-items: center; gap: 0.6rem; width: 100%;
    padding: 0.45rem 0.65rem; background: transparent; border: none;
    color: var(--text); cursor: pointer; text-align: left; font-size: 0.85rem;
  }
  .onhead:hover { background: var(--bg-hover); }
  .onhead .title { font-weight: 600; color: var(--accent); }
  .onhead .hint { color: var(--text-muted); font-size: 0.78rem; }
  .onhead .chevron { color: var(--text-dim); font-size: 0.7rem; width: 1rem; text-align: center; }
  .onbody { padding: 0.5rem 0.75rem 0.75rem; border-top: 1px solid var(--border); }
  ul.bindings { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 0.25rem; }
  ul.bindings li { background: var(--bg-hover); border-radius: 4px; }
  ul.bindings li.expanded { background: var(--bg-hover); }
  .bindinghead { display: flex; align-items: center; gap: 0.6rem; width: 100%; padding: 0.45rem 0.65rem; background: transparent; border: none; color: var(--text); cursor: pointer; text-align: left; font-size: 0.85rem; }
  .bindinghead:hover { background: var(--bg-hover); }
  .sw { font-family: ui-monospace, Consolas, monospace; min-width: 2.5rem; color: var(--text); font-weight: 600; }
  .mode { color: var(--text-muted); font-size: 0.75rem; min-width: 7rem; }
  .label { flex: 1; color: var(--text); }
  .empty { flex: 1; color: var(--text-dim); font-style: italic; }
  .swatch { display: inline-block; width: 14px; height: 14px; border-radius: 50%; border: 1px solid var(--border-strong); }
  .swatch.off { opacity: 0.7; }
  .chevron { color: var(--text-dim); font-size: 0.7rem; width: 1rem; text-align: right; }
  .bindingbody { padding: 0.5rem 0.75rem 0.75rem; border-top: 1px solid var(--border); }
  .bindingbody.emptybody { display: flex; align-items: center; justify-content: flex-end; }
  .bindingfoot { display: flex; justify-content: space-between; gap: 0.5rem; margin-top: 0.5rem; }
  .bindingfoot .snippet-save {
    background: var(--bg-card); border: 1px solid var(--border-strong); color: var(--text-muted);
    padding: 0.3rem 0.65rem; border-radius: 4px; cursor: pointer; font-size: 0.78rem;
  }
  .bindingfoot .snippet-save:hover { border-color: var(--accent-border); color: var(--accent); background: var(--accent-bg); }
  .bindingfoot .unbind {
    background: transparent; border: 1px solid var(--err-border); color: var(--err);
    padding: 0.3rem 0.65rem; border-radius: 4px; cursor: pointer; font-size: 0.78rem;
  }
  .bindingfoot .unbind:hover { background: var(--err-bg); }
  .orphans { margin-top: 0.75rem; padding: 0.5rem 0.6rem; border: 1px dashed var(--border-strong); border-radius: 4px; }
  .orphans__title { margin: 0 0 0.25rem; font-weight: 600; }
  .orphans__hint { margin: 0 0 0.5rem; font-size: 0.8rem; color: var(--text-muted); }
  .orphans ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 0.35rem; }
  .orphan { display: flex; align-items: center; gap: 0.6rem; }
  .orphan .sw { font-weight: 600; min-width: 3rem; }
  .orphan .label { flex: 1; color: var(--text-muted); }
  .orphan .unbind { background: transparent; border: 1px solid var(--border); border-radius: 4px; padding: 0.2rem 0.6rem; cursor: pointer; color: inherit; font: inherit; }
  .orphan .unbind:hover { background: var(--err-bg); }
  .row { display: flex; gap: 0.75rem; align-items: end; flex-wrap: wrap; margin-bottom: 0.75rem; }
  .row label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.7rem; color: var(--text-muted); }
  .row input, .row select, .msg input, .msg select, .addmsg select {
    background: var(--bg); color: var(--text); border: 1px solid var(--border-strong); padding: 0.25rem 0.4rem; border-radius: 3px; font-size: 0.8rem;
  }
  .toggle { flex-direction: row !important; align-items: center; gap: 0.4rem !important; color: var(--text) !important; }
  fieldset.action { border: 1px solid var(--border); border-radius: 4px; padding: 0.5rem 0.6rem; margin-bottom: 0.5rem; }
  fieldset.action legend { color: var(--accent); padding: 0 0.4rem; font-size: 0.75rem; }
  .msg { display: flex; gap: 0.4rem; align-items: end; flex-wrap: wrap; margin-bottom: 0.35rem; padding: 0.35rem; background: var(--bg-elevated); border-radius: 3px; }
  .param { display: flex; flex-direction: column; gap: 0.15rem; font-size: 0.7rem; color: var(--text-muted); }
  .param span { white-space: nowrap; }
  .rm { background: rgba(239,155,155,0.08); border-color: rgba(239,155,155,0.35); color: var(--err); padding: 0.2rem 0.5rem; cursor: pointer; border-radius: 3px; }
  .addmsg { display: flex; gap: 0.4rem; margin-top: 0.3rem; }
  .addmsg button { background: var(--accent-bg); color: var(--accent); border: 1px solid var(--accent-border); padding: 0.25rem 0.5rem; cursor: pointer; border-radius: 3px; font-size: 0.8rem; }
  .addmsg button:hover { background: var(--accent-hover-bg); }

  /* Undo/redo toolbar */
  .editor-toolbar { display: flex; justify-content: flex-end; margin-bottom: 0.5rem; }
  .undoredo { display: flex; gap: 0.35rem; }
  .undoredo button {
    background: var(--bg-hover); color: var(--text-muted); border: 1px solid var(--border-strong);
    padding: 0.25rem 0.6rem; border-radius: 4px; cursor: pointer; font-size: 0.78rem; font-family: inherit;
  }
  .undoredo button:hover:not(:disabled) { border-color: var(--border-strong); color: var(--text); background: var(--bg-elevated); }
  .undoredo button:disabled { opacity: 0.4; cursor: default; }

  /* Pedal map */
  .pedalmap-wrap { background: var(--bg-hover); border-radius: 6px; padding: 0.4rem 0.5rem 0.5rem; margin-bottom: 0.75rem; }
  .pmhead { display: flex; align-items: center; justify-content: space-between; padding: 0.15rem 0.3rem 0.3rem; }
  .pmtitle { font-size: 0.78rem; font-weight: 600; color: var(--accent); }

  /* Inline help affordance next to a field label */
  .lbl-with-help { display: inline-flex; align-items: center; gap: 0.3rem; }

  /* Snippet paste dropdown on an empty switch */
  .emptybody { gap: 0.5rem; }
  .paste-select {
    background: var(--bg); color: var(--text); border: 1px solid var(--border-strong);
    padding: 0.25rem 0.4rem; border-radius: 3px; font-size: 0.8rem;
  }

  /* Selected switch row (from the pedal map) */
  ul.bindings li.selected { box-shadow: inset 0 0 0 1px var(--accent-border); }

  /* Per-patch expression override block */
  .exphelp { margin: 0 0 0.6rem; font-size: 0.72rem; color: var(--text-muted); line-height: 1.4; }
  .expjack { margin-bottom: 0.55rem; }
  .expjack:last-child { margin-bottom: 0; }
  .expover {
    display: flex; align-items: center; gap: 0.4rem;
    font-size: 0.78rem; color: var(--text); margin-bottom: 0.35rem;
  }
  .expjackname {
    font-family: ui-monospace, Consolas, monospace; font-weight: 600;
    color: var(--accent);
  }
  .param.inv { flex-direction: column; }
  .param.inv input[type="checkbox"] { align-self: flex-start; }

  /* ---------- mobile ---------- */
  @media (max-width: 767px) {
    .patchhead {
      flex-direction: column;
      align-items: stretch;
      gap: 0.5rem;
    }
    .patchhead label { font-size: 0.72rem; }
    .row {
      flex-direction: column;
      gap: 0.45rem;
      margin-bottom: 0.5rem;
    }
    .row label { font-size: 0.68rem; }
    .row input, .row select {
      width: 100%;
      font-size: 0.9rem;
      padding: 0.45rem 0.5rem;
      min-height: 44px;
    }
    .bindinghead {
      padding: 0.55rem 0.5rem;
      gap: 0.4rem;
      font-size: 0.8rem;
      min-height: 44px;
    }
    .sw { min-width: 2rem; font-size: 0.75rem; }
    .mode { min-width: 5rem; font-size: 0.7rem; }
    .bindingbody { padding: 0.4rem 0.5rem 0.55rem; }
    .bindingfoot { flex-direction: column; gap: 0.35rem; }
    .msg input, .msg select, .addmsg select {
      width: 100%;
      font-size: 0.9rem;
      padding: 0.45rem 0.5rem;
      min-height: 44px;
    }
    .pedalmap-wrap { padding: 0.3rem; }
  }
</style>
