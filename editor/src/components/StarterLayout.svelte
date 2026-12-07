<script lang="ts">
  // Starter layout dialog: the banks in use and what each switch does, then
  // one run that writes a patch for every rig of those banks. The plan and the
  // run are in lib/starter-layout.ts; this is the form around them.
  import { onMount, untrack } from "svelte";
  import { cmd, sendAndAwait, type Manifest } from "../lib/protocol";
  import { getBankCount } from "../lib/bank-layout";
  import { CAPTAIN_10, type HardwareLayout } from "../lib/hardware";
  import {
    STARTER_DEFAULT_BANKS, StarterLayoutError, applyStarterLayout, defaultChoice, loadChoice, roleRig, saveChoice,
    ROLE_BANK_BOTH, starterBanks, starterKit, starterPlan, type StarterChoice, type StarterMessage, type StarterOutcome, type StarterPlace,
    type StarterPlan, type StarterResult, type StarterRole,
  } from "../lib/starter-layout";

  type Props = {
    manifest: Manifest | null;
    activeKind: string;
    /** The active profile's settings. */
    device: Record<string, unknown> | null;
    hardware?: HardwareLayout;
    /** After every run that wrote something, complete or not: the pedal's
     *  patches and settings are to be read again. */
    onWritten?: (outcome: StarterOutcome) => void;
    onClose: () => void;
  };
  let { manifest, activeKind, device, hardware = CAPTAIN_10, onWritten, onClose }: Props = $props();

  let kit = $derived(starterKit(manifest, activeKind, device));
  let maxBank = $derived(kit?.select.maxBank ?? 1);

  // Which places have a patch is read from the pedal, here and again when a
  // run starts. The app's own copy of the list is empty until the pedal's
  // list arrives: a plan made from it too early would take every place for
  // free and write over the patches of the profile.
  let places = $state.raw<StarterPlace[] | null>(null);
  let listError = $state("");
  let banks = $state<number | null>(untrack(() => Math.min(maxBank, STARTER_DEFAULT_BANKS)));
  let banksTouched = false;

  async function readPlaces(): Promise<StarterPlace[]> {
    const reply = await sendAndAwait({ type: "LIST_PATCHES" }, 10000);
    if (reply.type !== "PATCH_LIST" || !Array.isArray(reply.patches)) throw new Error("the pedal did not send its patch list");
    return reply.patches.map(({ bank, slot }) => ({ bank, slot }));
  }

  async function refresh() {
    listError = "";
    try {
      const read = await readPlaces();
      places = read;
      // Banks offered at first: the default, or as many as the profile has
      // already, so a second run starts from what is there.
      if (!banksTouched) {
        const highest = Math.max(0, ...read.map(place => place.bank).filter(bank => bank <= maxBank));
        banks = Math.min(maxBank, Math.max(STARTER_DEFAULT_BANKS, highest));
      }
    } catch (failure) {
      listError = failure instanceof Error ? failure.message : String(failure);
    }
  }
  onMount(() => { void refresh(); });
  let choice = $state<StarterChoice>(untrack(() => (kit ? loadChoice(kit, hardware) : {})));
  let replaceExisting = $state(false);
  let running = $state(false);
  let progress = $state<{ done: number; total: number } | null>(null);
  let error = $state("");

  let validBanks = $derived(kit ? starterBanks(kit, banks) : null);
  // The plan follows the list that was read, except during a run, which makes
  // its own from a list read at that moment: that one is shown while it runs.
  let runningPlan = $state.raw<StarterPlan | null>(null);
  let livePlan = $derived(kit && validBanks !== null && places !== null
    ? starterPlan(kit, hardware, validBanks, choice, places) : null);
  let plan = $derived(runningPlan ?? livePlan);
  let writes = $derived(plan ? plan.create.length + (replaceExisting ? plan.existing.length : 0) : 0);
  let nothingToDo = $derived(!!plan && writes === 0 && !plan.deviceChanged);

  // The picker's entries under their headings, in the kit's order.
  let groups = $derived.by(() => {
    const out: Array<{ name: string; roles: StarterRole[] }> = [];
    for (const role of kit?.roles ?? []) {
      if (!role.group) continue;
      const group = out.find(entry => entry.name === role.group);
      if (group) group.roles.push(role); else out.push({ name: role.group, roles: [role] });
    }
    return out;
  });

  let missingRigs = $derived.by(() => {
    if (!kit) return [];
    const loaded = new Set(Object.values(choice).map(roleRig));
    return Array.from({ length: kit.rigs }, (_, index) => index + 1).filter(rig => !loaded.has(rig));
  });
  let changesBank = $derived(Object.values(choice).some(role => role.startsWith("bank_")));
  let bankOnOneSwitch = $derived(Object.values(choice).includes(ROLE_BANK_BOTH));
  let navigationLimit = $derived(getBankCount(device));

  function setRole(sw: string, role: string) { choice = { ...choice, [sw]: role }; }
  function suggested() { if (kit) choice = defaultChoice(kit, hardware); }
  function close() { if (!running) onClose(); }
  function onKey(event: KeyboardEvent) { if (event.key === "Escape") close(); }

  const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "es"}`;

  // PUT_PATCH, SAVE_NOW and GET_PATCH are safe to repeat: a slow but
  // successful write is simply written again (see restoreBackup).
  async function send(message: StarterMessage) {
    try { return await sendAndAwait({ ...message }, 8000); }
    catch (failure) {
      if (!String(failure).toLowerCase().includes("timeout")) throw failure;
      return await sendAndAwait({ ...message }, 12000);
    }
  }

  async function run() {
    if (!kit || validBanks === null || !plan || running || nothingToDo) return;
    running = true; error = ""; progress = null;
    saveChoice(hardware, choice);
    let result: StarterResult = { created: 0, updated: 0 };
    let complete = false, started = false, wasEmpty = false, total = 0;
    try {
      // The list as it is now decides which places are free, not the one the
      // window was opened with.
      const fresh = await readPlaces();
      places = fresh;
      wasEmpty = fresh.length === 0;
      const runPlan = starterPlan(kit, hardware, validBanks, choice, fresh);
      total = runPlan.create.length + (replaceExisting ? runPlan.existing.length : 0);
      if (total > 0 || runPlan.deviceChanged) {
        runningPlan = runPlan;
        progress = { done: 0, total };
        started = true;
        result = await applyStarterLayout(kit, runPlan, replaceExisting, {
          send,
          putGlobal: next => cmd.putGlobal(next),
          progress: (done, all) => { progress = { done, total: all }; },
        });
        complete = true;
      }
    } catch (failure) {
      if (failure instanceof StarterLayoutError) result = failure.result;
      const reason = failure instanceof Error ? failure.message : String(failure);
      const written = result.created + result.updated;
      error = started
        ? `Stopped after ${written} of ${total} patches: ${reason}. `
          + (written ? "The patches written so far are saved. " : "")
          + "Check the connection and run the starter layout again: it continues where it stopped."
        : `The pedal's patches could not be read: ${reason}. Nothing was written. Check the connection and try again.`;
    } finally {
      running = false;
      runningPlan = null;
      if (started) onWritten?.({ ...result, complete, wasEmpty });
    }
    if (complete) onClose();
    else void refresh();        // what the summary says follows what is on the pedal now
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="overlay" onclick={close} role="presentation"></div>
<div class="modal" role="dialog" aria-modal="true" aria-labelledby="starter-title">
  <h3 id="starter-title">Starter layout</h3>
  {#if !kit}
    <p class="lede">
      The starter layout needs a profile that selects rigs by bank and number:
      a Kemper Player, or a PROFILER in Performance mode.
    </p>
    <div class="actions"><button onclick={close}>Close</button></div>
  {:else}
    <p class="lede">
      Sets this profile up to follow your Kemper: a patch for every rig of the
      banks you use, with the same switches in each. You can change any patch
      afterwards in the Editor.
    </p>

    <label class="banks">Banks you use
      <input type="number" min="1" max={maxBank} step="1" bind:value={banks} disabled={running}
             oninput={() => { banksTouched = true; }} />
      <span class="hint">1 to {maxBank}, with {kit.rigs} rigs each. Run this again later to add banks.</span>
    </label>

    <fieldset class="switches" disabled={running}>
      <legend>What each switch does</legend>
      {#each hardware.rows as row}
        <div class="pedalrow" style="--cols: {row.length}">
          {#each row as sw}
            <label class="sw">
              <span class="id">{sw}</span>
              <select aria-label={`Switch ${sw}`} value={choice[sw] ?? ""}
                      onchange={(event) => setRole(sw, event.currentTarget.value)}>
                <option value="">Nothing</option>
                {#each groups as group}
                  <optgroup label={group.name}>
                    {#each group.roles as role}<option value={role.id}>{role.label}</option>{/each}
                  </optgroup>
                {/each}
              </select>
            </label>
          {/each}
        </div>
      {/each}
      <button type="button" class="link" onclick={suggested}>Suggested layout</button>
    </fieldset>

    {#if missingRigs.length}
      <p class="note">
        No switch loads rig {missingRigs.join(", ")}. Those rigs still get a
        patch: load them on the Kemper or in Stage.
      </p>
    {/if}
    {#if bankOnOneSwitch}
      <p class="note">Bank up/down: a press goes to the next bank, a long hold to the one before.</p>
    {/if}
    {#if !changesBank}
      <p class="note">No switch changes bank. Stage can, and so can a long hold set in Settings, Global long-press.</p>
    {/if}
    {#if validBanks !== null && validBanks > navigationLimit}
      <p class="note">
        Settings, Banks limits bank steps to {navigationLimit}
        {navigationLimit === 1 ? "bank" : "banks"}: raise Number of banks there to reach the others with your feet.
      </p>
    {/if}

    {#if validBanks === null}
      <p class="warn" role="alert">Enter a whole number of banks from 1 to {maxBank}.</p>
    {:else if !plan && listError}
      <p class="warn" role="alert">
        The pedal's patches could not be read: {listError}.
        <button type="button" class="link" onclick={refresh}>Read again</button>
      </p>
    {:else if !plan}
      <p class="note" role="status">Reading the pedal's patches…</p>
    {:else}
      <p class="summary">
        {#if plan.create.length}
          Creates {plural(plan.create.length, "patch")}{plan.existing.length ? "." : `: ${validBanks} ${validBanks === 1 ? "bank" : "banks"} of ${kit.rigs} rigs.`}
        {:else}
          Every rig of {validBanks === 1 ? "this bank" : "these banks"} has a patch already.
        {/if}
        {#if plan.existing.length}
          {plural(plan.existing.length, "patch")} of {validBanks === 1 ? "this bank" : "these banks"}
          {plan.existing.length === 1 ? "exists" : "exist"} already and
          {plan.existing.length === 1 ? "is" : "are"} kept as {plan.existing.length === 1 ? "it is" : "they are"}.
        {/if}
      </p>
      {#if plan.existing.length}
        <label class="check">
          <input type="checkbox" bind:checked={replaceExisting} disabled={running} />
          <span>
            Give {plan.existing.length === 1 ? "the existing patch" : `the ${plan.existing.length} existing patches`} these switches too.
            This replaces what their switches do; names, colours and what they send on enter stay.
          </span>
        </label>
      {/if}
      {#if nothingToDo}
        <p class="note">Nothing to write: the rig switches are set as chosen already.</p>
      {/if}
    {/if}

    {#if running && progress}
      <div class="progress" role="status">
        <progress value={progress.done} max={Math.max(1, progress.total)}></progress>
        <span>Writing {progress.done} of {progress.total}…</span>
      </div>
    {:else if running}
      <p class="note" role="status">Reading the pedal's patches…</p>
    {/if}
    {#if error}<p class="warn" role="alert">{error}</p>{/if}

    <div class="actions">
      <button onclick={close} disabled={running}>Cancel</button>
      <button class="primary" onclick={run} disabled={running || !plan || nothingToDo}>
        {running ? "Writing…" : "Create layout"}
      </button>
    </div>
  {/if}
</div>

<style>
  .overlay { position: fixed; inset: 0; background: var(--overlay-bg); z-index: 90; }
  .modal {
    position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%);
    background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px;
    z-index: 100; width: min(760px, 94vw); max-height: 92vh; overflow: auto;
    padding: 1rem 1.1rem; color: var(--text); box-shadow: var(--shadow-modal);
  }
  h3 { margin: 0 0 0.5rem; color: var(--text); }
  .lede { margin: 0 0 0.9rem; color: var(--text-muted); font-size: 0.85rem; line-height: 1.5; }
  label { font-size: 0.75rem; color: var(--text-muted); }
  .banks { display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem 0.6rem; margin-bottom: 0.9rem; }
  .banks input { width: 4.5rem; }
  .hint { color: var(--text-dim); font-size: 0.72rem; }
  input[type="number"], select {
    background: var(--bg); color: var(--text); border: 1px solid var(--border-strong);
    padding: 0.35rem 0.45rem; border-radius: 3px; font-size: 0.82rem; font-family: inherit;
  }
  .switches { border: 1px solid var(--border); border-radius: 5px; padding: 0.6rem 0.7rem 0.5rem; margin: 0 0 0.7rem; min-width: 0; }
  .switches legend { padding: 0 0.35rem; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--accent); }
  .pedalrow { display: grid; grid-template-columns: repeat(var(--cols, 5), minmax(0, 1fr)); gap: 0.45rem; margin-bottom: 0.5rem; }
  .sw { display: flex; flex-direction: column; gap: 0.2rem; min-width: 0; }
  .sw .id {
    align-self: flex-start; min-width: 2.2rem; text-align: center; text-transform: uppercase;
    background: var(--accent-bg); color: var(--accent); border: 1px solid var(--accent-border);
    border-radius: 3px; padding: 0.05rem 0.3rem; font-size: 0.72rem; font-weight: 600;
  }
  .sw select { width: 100%; min-width: 0; }
  .link {
    background: transparent; border: none; padding: 0; color: var(--accent);
    font-size: 0.75rem; cursor: pointer; text-decoration: underline;
  }
  .summary { margin: 0 0 0.5rem; font-size: 0.85rem; }
  .note { margin: 0 0 0.5rem; color: var(--text-muted); font-size: 0.78rem; }
  .check { display: flex; gap: 0.5rem; align-items: flex-start; margin-bottom: 0.6rem; font-size: 0.8rem; color: var(--text); }
  .warn { background: var(--warn-bg); color: var(--warn-text); padding: 0.4rem 0.55rem; border-radius: 3px; font-size: 0.8rem; margin: 0 0 0.6rem; }
  .progress { display: flex; align-items: center; gap: 0.6rem; font-size: 0.8rem; color: var(--text-muted); margin-bottom: 0.6rem; }
  .progress progress { flex: 1; height: 0.5rem; accent-color: var(--accent); }
  .actions { display: flex; gap: 0.5rem; justify-content: flex-end; margin-top: 0.8rem; }
  button { padding: 0.4rem 0.8rem; background: var(--bg-hover); border: 1px solid var(--border-strong); color: var(--text); border-radius: 4px; cursor: pointer; font-size: 0.82rem; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button.primary { background: var(--accent-bg); color: var(--accent); border-color: var(--accent-border); font-weight: 600; }
  @media (max-width: 640px) {
    .pedalrow { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
</style>
