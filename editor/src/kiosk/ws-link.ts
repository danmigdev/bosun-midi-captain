// Kiosk transport: a WebSocket to the bosun-hub, presented to the rest
// of the app as the same `invoke("send_command" | "drain_inbox" | ...)`
// plus `listen("firmware-data-ready" | "firmware-disconnected" | ...)`
// surface the Tauri build uses. `vite.stage-kiosk.config.ts` aliases
// `@tauri-apps/api/core` and `@tauri-apps/api/event` onto the two thin
// wrappers next to this file, so `src/lib/protocol.ts` and
// `components/StageView.svelte` run unchanged.
//
// The hub sends one protocol line per WebSocket text message, plus
// `{"type":"HUB","link":"up"|"down"}` frames reporting whether the hub
// itself is talking to the pedal. Those are handled here (they drive the
// reconnecting/reconnected events) and never reach the firmware bus.
// While the hub updates the Captain's firmware they also carry
// `"update": {"phase", "detail"}` (reported as `hub-update`), and while
// the Captain's screensaver is on, `up` frames carry
// `"screensaver": {"effect"}` (reported as `hub-screensaver`). Every frame
// also describes the Pi's own radios for Stage's status icons: `bluetooth`
// while its Bluetooth service is ready, `wifi` while its Wi-Fi is up
// (lib/hub-radios.ts; reported as `hub-radios`).

import {
  NO_RADIOS, parseHubRadios, sameHubBluetooth, sameHubWifi, type HubRadios,
} from "../lib/hub-radios";

type Handler = (event: { payload: unknown }) => void;

/** The hub's running firmware update or recovery check. */
export type HubUpdate = { phase: string; detail: string };

/** The concrete effect on the Captain's screen; its Mix setting rotates these. */
export type ScreensaverEffect = "bounce" | "breathe" | "drift";
/** The Captain's screensaver while it is on. */
export type HubScreensaver = { effect: ScreensaverEffect };

const SCREENSAVER_EFFECTS: readonly string[] = ["bounce", "breathe", "drift"];

const RECONNECT_BACKOFF_MS = [500, 1000, 2000, 3000, 5000];

function parseUpdate(value: unknown): HubUpdate | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
  const { phase, detail } = value as Record<string, unknown>;
  if (typeof phase !== "string" || !phase) return null;
  return { phase, detail: typeof detail === "string" ? detail : "" };
}

function parseScreensaver(value: unknown): HubScreensaver | null {
  if (value === null || typeof value !== "object" || Array.isArray(value)) return null;
  const { effect } = value as Record<string, unknown>;
  // An effect from newer firmware still covers Stage, with the calmest one.
  return {
    effect: typeof effect === "string" && SCREENSAVER_EFFECTS.includes(effect)
      ? effect as ScreensaverEffect : "breathe",
  };
}

function wsUrl(): string {
  const override = new URLSearchParams(location.search).get("ws");
  if (override) return override;
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  // The hub serves the kiosk bundle on :8080 and the protocol WS on :8081
  // of the same host.
  return `${proto}//${location.hostname}:8081/`;
}

class WsLink {
  private ws: WebSocket | null = null;
  private socketGeneration = 0;
  private reopenTimer: ReturnType<typeof setTimeout> | null = null;
  private inbox: string[] = [];
  private doorbell: (() => void) | null = null;
  private listeners = new Map<string, Set<Handler>>();
  private wantOpen = false;
  private backoffStep = 0;
  private socketOpen = false;
  linkUp = false;
  /** Kept across a socket drop: only a HUB frame says the update ended. */
  update: HubUpdate | null = null;
  /** Cleared when the socket drops: without the hub, Stage cannot know it. */
  screensaver: HubScreensaver | null = null;
  /** The Pi's Bluetooth and Wi-Fi; cleared when the socket drops, like the screensaver. */
  radios: HubRadios = NO_RADIOS;

  start(): void {
    if (this.wantOpen) return;
    this.wantOpen = true;
    this.open();
  }

  private open(): void {
    const generation = ++this.socketGeneration;
    let ws: WebSocket;
    try {
      ws = new WebSocket(wsUrl());
    } catch {
      this.scheduleReopen(generation);
      return;
    }
    this.ws = ws;

    ws.onopen = () => {
      if (generation !== this.socketGeneration || this.ws !== ws) return;
      this.socketOpen = true;
      this.backoffStep = 0;
      // Opening the browser-to-hub socket does not mean the Captain link is
      // ready. The hub always follows with an authoritative HUB up/down
      // frame; only HUB up may trigger bootstrap traffic. Emitting here used
      // to race commands ahead of that frame, where the hub correctly dropped
      // them because no upstream link existed yet.
    };

    ws.onmessage = (ev) => {
      if (generation !== this.socketGeneration || this.ws !== ws) return;
      const raw = typeof ev.data === "string" ? ev.data : "";
      for (const line of raw.split("\n")) {
        const s = line.trim();
        if (!s) continue;
        if (this.handleControl(s)) continue;
        this.inbox.push(s);
      }
      this.doorbell?.();
    };

    ws.onclose = () => {
      if (generation !== this.socketGeneration || this.ws !== ws) return;
      this.socketOpen = false;
      this.linkUp = false;
      this.ws = null;
      this.showScreensaver(null);
      this.showRadios(NO_RADIOS);
      if (this.wantOpen) {
        this.emit("firmware-disconnected");
        this.scheduleReopen(generation);
      }
    };

    ws.onerror = () => {
      if (generation !== this.socketGeneration || this.ws !== ws) return;
      try { ws.close(); } catch { /* noop */ }
    };
  }

  private scheduleReopen(generation: number): void {
    if (this.reopenTimer !== null) return;
    const delay = RECONNECT_BACKOFF_MS[
      Math.min(this.backoffStep, RECONNECT_BACKOFF_MS.length - 1)
    ];
    this.backoffStep += 1;
    this.emit("firmware-reconnecting");
    this.reopenTimer = setTimeout(() => {
      this.reopenTimer = null;
      if (this.wantOpen && generation === this.socketGeneration) this.open();
    }, delay);
  }

  /** Returns true if the line was a hub control frame (not a firmware line). */
  private handleControl(line: string): boolean {
    if (line.indexOf('"HUB"') === -1) return false;
    try {
      const obj = JSON.parse(line) as {
        type?: string; link?: string; update?: unknown; screensaver?: unknown;
      };
      if (obj.type !== "HUB") return false;
      const update = parseUpdate(obj.update);
      if (update?.phase !== this.update?.phase || update?.detail !== this.update?.detail) {
        this.update = update;
        this.emit("hub-update", update);
      }
      // Present only while the screensaver is on; a lost Captain link is off.
      this.showScreensaver(obj.link === "up" ? parseScreensaver(obj.screensaver) : null);
      // The Pi's radios do not depend on the Captain: every frame has them.
      this.showRadios(parseHubRadios(obj));
      // The hub refuses Stage's requests while it updates the Captain. Stay
      // down until the frame without `update`, whose "up" then resyncs Stage
      // like any reconnect.
      const up = obj.link === "up" && update === null;
      if (up !== this.linkUp) {
        this.linkUp = up;
        this.emit(up ? "firmware-reconnected" : "firmware-disconnected");
      }
      return true;
    } catch {
      return false;
    }
  }

  private showScreensaver(next: HubScreensaver | null): void {
    if (next?.effect === this.screensaver?.effect) return;
    this.screensaver = next;
    this.emit("hub-screensaver", next);
  }

  private showRadios(next: HubRadios): void {
    if (sameHubBluetooth(next.bluetooth, this.radios.bluetooth)
        && sameHubWifi(next.wifi, this.radios.wifi)) return;
    this.radios = next;
    this.emit("hub-radios", next);
  }

  // -- surface used by the tauri-core / tauri-event shims ---------------

  send(line: string): void {
    if (this.socketOpen && this.ws) {
      this.ws.send(line.replace(/\r?\n$/, ""));
    }
  }

  drain(): string[] {
    const out = this.inbox;
    this.inbox = [];
    return out;
  }

  isConnected(): boolean {
    return this.socketOpen && this.linkUp;
  }

  on(event: string, handler: Handler): () => void {
    if (event === "firmware-data-ready") {
      this.doorbell = () => handler({ payload: null });
      return () => { this.doorbell = null; };
    }
    let set = this.listeners.get(event);
    if (!set) { set = new Set(); this.listeners.set(event, set); }
    set.add(handler);
    return () => { set!.delete(handler); };
  }

  private emit(event: string, payload: unknown = null): void {
    const set = this.listeners.get(event);
    if (set) for (const h of set) h({ payload });
    try { window.dispatchEvent(new CustomEvent(event, { detail: payload })); } catch { /* noop */ }
  }

  /** Test hook: drop the current socket and let the next start() open a
   *  fresh one. Keeps the doorbell/listener registrations, which
   *  protocol.ts installs once per process. */
  __cycleSocketForTest(): void {
    ++this.socketGeneration;
    if (this.reopenTimer !== null) clearTimeout(this.reopenTimer);
    this.reopenTimer = null;
    const old = this.ws;
    if (old) {
      old.onopen = null;
      old.onclose = null;
      old.onmessage = null;
      old.onerror = null;
      try { old.close(); } catch { /* noop */ }
    }
    this.ws = null;
    this.inbox = [];
    this.socketOpen = false;
    this.linkUp = false;
    this.update = null;
    this.screensaver = null;
    this.radios = NO_RADIOS;
    this.backoffStep = 0;
    this.wantOpen = false;
  }
}

export const wsLink = new WsLink();
