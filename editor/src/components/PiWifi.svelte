<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import {
    applyHubWifi, hasStoredPassword, hubWifiStatus, wifiRequestProblems, WIFI_MODES,
    type WifiApplyRequest, type WifiMode, type WifiStatus,
  } from "../lib/pi-wifi";

  type Props = {
    connected: boolean;
    /** Connected through a Raspberry Pi hub (network or Bluetooth). */
    networkSession: boolean;
  };
  let { connected, networkSession }: Props = $props();

  const MODE_LABELS: Record<WifiMode, string> = { hotspot: "Hotspot", client: "Home Wi-Fi", off: "Off" };
  const CHANGE_WARNING = "The Raspberry Pi changes its Wi-Fi now. If this phone or computer reaches the Pi "
    + "over Wi-Fi, the connection may drop: reconnect afterwards over the new Wi-Fi, Ethernet or Bluetooth.";
  const OFF_WARNING = "The Raspberry Pi turns its Wi-Fi off now. If this phone or computer reaches the Pi "
    + "over Wi-Fi, the connection drops. Turn it back on with the Wi-Fi on/off footswitch shortcut, "
    + "or connect over Ethernet or Bluetooth.";
  /** While a change runs elsewhere (the footswitch shortcut), check again for about 90 s. */
  const BUSY_POLL_MS = 2000;
  const BUSY_POLLS = 45;

  let status = $state<WifiStatus | null>(null);
  let mode = $state<WifiMode>("hotspot");
  let hotspotSsid = $state("");
  let country = $state("");
  let clientSsid = $state("");
  // Only ever in memory: cleared by every Apply and mode change, never stored or logged.
  let password = $state("");
  let showPassword = $state(false);
  let attempted = $state(false);
  let confirming = $state(false);
  let applying = $state(false);
  let refreshing = $state(false);
  let progress = $state("");
  let message = $state("");
  let failure = $state("");
  let destroyed = false;
  let edited = false;
  let following = false;
  let ticket = 0;
  let controller: AbortController | null = null;

  let shown = $derived(connected && networkSession && status?.supported === true);
  let locked = $derived(applying || confirming);
  let keepsPassword = $derived(mode !== "off"
    && hasStoredPassword(status, mode, mode === "client" ? clientSsid : hotspotSsid));
  let problems = $derived(wifiRequestProblems(request(), status));

  function request(): WifiApplyRequest {
    if (mode === "off") return { mode: "off" };
    const secret = password === "" ? {} : { password };
    if (mode === "client") return { mode: "client", ssid: clientSsid, ...secret };
    return { mode: "hotspot", ssid: hotspotSsid, country: country.trim().toUpperCase(), ...secret };
  }

  /** Fill the form from what the Pi reports. */
  function seed(next: WifiStatus) {
    mode = next.mode ?? "hotspot";
    hotspotSsid = next.hotspot.ssid ?? "";
    country = next.hotspot.country ?? "";
    clientSsid = next.client.ssid ?? "";
    password = ""; showPassword = false;
    attempted = false; confirming = false; edited = false;
  }

  async function load() {
    const mine = ++ticket;
    status = null; message = ""; failure = "";
    if (!connected || !networkSession) return;
    let next: WifiStatus | null;
    try { next = await hubWifiStatus(); } catch { next = null; }
    if (mine !== ticket || destroyed) return;
    status = next;
    if (next?.supported) { seed(next); void followBusy(); }
  }
  $effect(() => {
    void connected; void networkSession;
    untrack(() => {
      // A change in progress cannot report back over a lost connection.
      if (!connected || !networkSession) controller?.abort();
      void load();
    });
  });

  async function refresh(quiet = false) {
    const mine = ++ticket;
    refreshing = true;
    if (!quiet) { message = ""; failure = ""; }
    try {
      const next = await hubWifiStatus();
      if (mine !== ticket || destroyed) return;
      const wasBusy = status?.busy === true;
      status = next;
      // A change made elsewhere finished: show it unless the form is being edited.
      if (wasBusy && !next.busy && next.supported && !edited && !locked) seed(next);
    } catch {
      if (mine === ticket && !destroyed && !quiet) failure = "The Raspberry Pi did not answer. Check the connection and try again.";
    } finally {
      if (mine === ticket) refreshing = false;
    }
  }

  async function followBusy() {
    if (following) return;
    following = true;
    try {
      for (let poll = 0; poll < BUSY_POLLS && status?.busy && !applying && !destroyed; ++poll) {
        await new Promise(resolve => setTimeout(resolve, BUSY_POLL_MS));
        if (destroyed || applying || !status?.busy) break;
        await refresh(true);
      }
    } finally { following = false; }
  }

  function chooseMode(next: WifiMode) {
    mode = next;
    password = ""; showPassword = false;
    attempted = false; edited = true;
    message = ""; failure = "";
  }

  function startApply() {
    message = ""; failure = "";
    attempted = true;
    if (problems.length === 0) confirming = true;
  }

  async function apply() {
    if (applying || problems.length > 0) return;
    const wanted = request();
    // From here the password exists only in this request.
    password = ""; showPassword = false;
    confirming = false; attempted = false;
    applying = true; message = ""; failure = "";
    progress = "Applying… Sending the new Wi-Fi settings.";
    const abort = new AbortController();
    controller = abort;
    try {
      const result = await applyHubWifi(wanted, {
        signal: abort.signal,
        onApplying: () => {
          if (!destroyed) progress = "Applying… The Raspberry Pi is changing its Wi-Fi. This can take up to a minute.";
        },
      });
      if (destroyed) return;
      status = result;
      // The Pi restores its previous Wi-Fi on a failure; the status line shows it.
      if (result.error) failure = `The change failed: ${result.error.replace(/\.$/, "")}.`;
      else { seed(result); message = "Wi-Fi settings applied."; }
    } catch (error) {
      if (!destroyed) failure = error instanceof Error ? error.message : String(error);
    } finally {
      if (controller === abort) controller = null;
      applying = false; progress = "";
    }
    if (!destroyed && status?.busy) void followBusy();
  }

  onDestroy(() => { destroyed = true; controller?.abort(); password = ""; });

  function quoted(name: string | null): string {
    return name ? ` "${name}"` : "";
  }

  function statusLine(s: WifiStatus): string {
    switch (s.mode) {
      case "hotspot": return `Hotspot${quoted(s.hotspot.ssid)} ${s.connected ? "is on" : "is not running"}.`;
      case "client": return s.connected
        ? `Home Wi-Fi: connected to${quoted(s.client.ssid)}.`
        : `Home Wi-Fi${quoted(s.client.ssid)}, not connected.`;
      case "off": return "Wi-Fi is off.";
      default: return "Wi-Fi mode unknown.";
    }
  }
</script>

{#snippet passwordField()}
  <div class="field">
    <label>Password
      <input type={showPassword ? "text" : "password"} value={password} disabled={locked}
             autocomplete="off" autocapitalize="off" spellcheck="false"
             oninput={(event) => { password = event.currentTarget.value; edited = true; }} />
    </label>
    <span class="note">{keepsPassword ? "Leave empty to keep the current password." : "8 to 63 characters."}</span>
    <label class="cb small">
      <input type="checkbox" bind:checked={showPassword} disabled={locked} />
      Show password
    </label>
  </div>
{/snippet}

{#if shown && status}
  <section class="block">
    <h3>Raspberry Pi Wi-Fi</h3>
    <p class="status" aria-live="polite">Now: {statusLine(status)}</p>
    {#if status.busy && !applying}
      <p class="hint">The Raspberry Pi is changing its Wi-Fi…</p>
    {/if}
    {#if status.error && !failure && !applying}
      <p class="hint small">Last change failed: {status.error}</p>
    {/if}

    <div class="modes" role="radiogroup" aria-label="Wi-Fi mode">
      {#each WIFI_MODES as value (value)}
        <label class="cb">
          <input type="radio" name="pi-wifi-mode" {value} checked={mode === value} disabled={locked}
                 onchange={() => chooseMode(value)} />
          {MODE_LABELS[value]}
        </label>
      {/each}
    </div>

    {#if mode === "hotspot"}
      <p class="hint">The Raspberry Pi runs its own Wi-Fi network. Phones and tablets join it to reach Bosun.</p>
      <div class="grid">
        <label>Hotspot name
          <input type="text" bind:value={hotspotSsid} oninput={() => edited = true} disabled={locked}
                 autocomplete="off" autocapitalize="off" spellcheck="false" />
        </label>
        {@render passwordField()}
        <label>Country
          <input class="country" type="text" maxlength="2" placeholder="US" bind:value={country}
                 oninput={() => edited = true} disabled={locked} autocomplete="off" spellcheck="false" />
        </label>
      </div>
      <p class="hint small">Country: the two-letter code of where you play, for example US, GB or IT. It sets the Wi-Fi channels allowed there.</p>
    {:else if mode === "client"}
      <p class="hint">The Raspberry Pi joins an existing Wi-Fi network, for example at home.</p>
      <div class="grid">
        <label>Network name
          <input type="text" bind:value={clientSsid} oninput={() => edited = true} disabled={locked}
                 autocomplete="off" autocapitalize="off" spellcheck="false" />
        </label>
        {@render passwordField()}
      </div>
    {:else}
      <p class="hint">The Raspberry Pi turns its Wi-Fi off. Ethernet and Bluetooth keep working.</p>
    {/if}

    {#if attempted}
      {#each problems as problem (problem)}<p class="err" role="alert">{problem}</p>{/each}
    {/if}

    {#if confirming}
      <div class="confirm" role="group" aria-label="Confirm the Wi-Fi change">
        <p>{mode === "off" ? OFF_WARNING : CHANGE_WARNING}</p>
        <div class="row">
          <button class="primary" onclick={apply} disabled={applying || !connected}>Apply now</button>
          <button onclick={() => confirming = false}>Cancel</button>
        </div>
      </div>
    {:else}
      <div class="row">
        <button class="primary" onclick={startApply} disabled={applying || status.busy || !connected}>
          {applying ? "Applying…" : "Apply…"}
        </button>
        <button onclick={() => refresh()} disabled={applying || refreshing}>Refresh</button>
      </div>
    {/if}

    {#if progress}<p class="hint" role="status">{progress}</p>{/if}
    {#if message}<p class="ok">{message}</p>{/if}
    {#if failure}<p class="err" role="alert">{failure}</p>{/if}
  </section>
{/if}

<style>
  .block { background: var(--bg-card); border: 1px solid var(--border); border-radius: 6px; padding: 0.85rem 1rem; margin-bottom: 0.85rem; }
  h3 { color: var(--accent); margin: 0 0 0.6rem; font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.05em; font-weight: 600; }
  .status { color: var(--text); font-size: 0.85rem; margin: 0 0 0.5rem; }
  .hint { color: var(--text-muted); font-size: 0.8rem; margin: 0.2rem 0 0.4rem; }
  .hint.small { font-size: 0.75rem; }
  .ok { color: var(--accent); font-size: 0.8rem; margin: 0.4rem 0 0; }
  .err { color: var(--err); font-size: 0.8rem; margin: 0.4rem 0 0; }
  .modes { display: flex; gap: 1rem; flex-wrap: wrap; margin: 0.2rem 0 0.4rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 0.6rem; }
  .field { display: flex; flex-direction: column; gap: 0.2rem; }
  .note { color: var(--text-muted); font-size: 0.7rem; }
  label { display: flex; flex-direction: column; gap: 0.2rem; font-size: 0.75rem; color: var(--text-muted); }
  label.cb { flex-direction: row; align-items: center; gap: 0.4rem; color: var(--text); font-size: 0.85rem; }
  label.cb.small { font-size: 0.75rem; color: var(--text-muted); }
  input { background: var(--bg); color: var(--text); border: 1px solid var(--border-strong); padding: 0.35rem 0.5rem; border-radius: 3px; font-size: 0.85rem; }
  input[type="checkbox"], input[type="radio"] { width: auto; }
  input.country { text-transform: uppercase; max-width: 5rem; }
  .confirm { margin-top: 0.6rem; padding: 0.6rem 0.75rem; border: 1px solid var(--border-strong); border-radius: 4px; }
  .confirm p { margin: 0; color: var(--warn-text); font-size: 0.8rem; }
  .row { display: flex; gap: 0.5rem; flex-wrap: wrap; margin: 0.6rem 0 0.2rem; }
  button { background: var(--bg-hover); color: var(--text); border: 1px solid var(--border-strong); padding: 0.45rem 0.9rem; border-radius: 4px; cursor: pointer; font-size: 0.85rem; }
  button:disabled { opacity: 0.45; cursor: not-allowed; }
  button.primary { background: var(--accent-bg); color: var(--accent); border-color: var(--accent-border); font-weight: 600; }
  button.primary:hover:not(:disabled) { background: var(--accent-hover-bg); }

  /* ---------- mobile ---------- */
  @media (max-width: 767px) {
    .block { padding: 0.5rem; margin-bottom: 0.5rem; }
    h3 { font-size: 0.9rem; }
    .grid { grid-template-columns: 1fr; gap: 0.4rem; }
    input[type="text"], input[type="password"] { width: 100%; font-size: 0.9rem; padding: 0.45rem 0.5rem; min-height: 44px; }
    input.country { max-width: none; }
    .row { flex-direction: column; align-items: stretch; }
    .row button { width: 100%; min-height: 44px; }
  }
</style>
