// Footswitch shortcuts: hold two switches together to reopen the Raspberry Pi's
// Bluetooth pairing or to turn its Wi-Fi off and on
// (docs/plans/20261205_124017_footswitch_shortcuts_and_pi_wifi.md).
// Stored per profile in device.json, only on firmware that reports
// DEVICE_INFO.shortcuts:
//   "shortcuts": {"hold_seconds": 2, "bluetooth_pairing": [], "wifi_toggle": []}
// Each shortcut is [] (off) or two distinct switch names of the model.

export const SHORTCUTS = ["bluetooth_pairing", "wifi_toggle"] as const;
export type ShortcutName = typeof SHORTCUTS[number];

export const SHORTCUT_LABELS: Record<ShortcutName, string> = {
  bluetooth_pairing: "Bluetooth pairing",
  wifi_toggle: "Wi-Fi on/off",
};

export const HOLD_SECONDS_MIN = 1;
export const HOLD_SECONDS_MAX = 10;
export const HOLD_SECONDS_DEFAULT = 2;

/** device.json "shortcuts" as the editor keeps it. A pair being edited can
 * hold "" for a select still set to Off; validation refuses that on save. */
export type ShortcutSettings = {
  hold_seconds: number | null;
  bluetooth_pairing: string[];
  wifi_toggle: string[];
  [key: string]: unknown;
};

export function isHoldSeconds(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value)
    && value >= HOLD_SECONDS_MIN && value <= HOLD_SECONDS_MAX;
}

/** A stored pair: two non-empty names, kept as written (even a repeated
 * name or one this pedal lacks, so the editor can point at it); anything
 * else is off, as the firmware reads it. */
export function readPair(value: unknown): string[] {
  return Array.isArray(value) && value.length === 2
    && value.every(name => typeof name === "string" && name !== "")
    ? [value[0] as string, value[1] as string] : [];
}

/** The stored settings with every field the editor binds to. Unknown keys
 * are kept in place; an out-of-range hold time reads as the firmware's default. */
export function withShortcutDefaults(value: unknown): ShortcutSettings {
  const stored = value && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {};
  return {
    ...stored,
    hold_seconds: isHoldSeconds(stored.hold_seconds) ? stored.hold_seconds : HOLD_SECONDS_DEFAULT,
    bluetooth_pairing: readPair(stored.bluetooth_pairing),
    wifi_toggle: readPair(stored.wifi_toggle),
  };
}

function samePair(a: readonly string[], b: readonly string[]): boolean {
  return a.length === 2 && b.length === 2
    && ((a[0] === b[0] && a[1] === b[1]) || (a[0] === b[1] && a[1] === b[0]));
}

/** Why these settings cannot be saved; empty when they can. */
export function shortcutProblems(settings: Pick<ShortcutSettings, ShortcutName | "hold_seconds">,
                                 switches: readonly string[]): string[] {
  const problems: string[] = [];
  if (!isHoldSeconds(settings.hold_seconds)) {
    problems.push(`Enter a hold time from ${HOLD_SECONDS_MIN} to ${HOLD_SECONDS_MAX} whole seconds.`);
  }
  const complete: Partial<Record<ShortcutName, string[]>> = {};
  for (const name of SHORTCUTS) {
    const label = SHORTCUT_LABELS[name];
    const pair = settings[name] ?? [];
    const chosen = pair.filter(item => item !== "");
    if (chosen.length === 0) continue;
    if (chosen.length !== 2) {
      problems.push(`${label}: choose two switches, or set both to Off.`);
      continue;
    }
    if (chosen[0] === chosen[1]) {
      problems.push(`${label}: choose two different switches.`);
      continue;
    }
    const missing = chosen.filter(item => !switches.includes(item));
    if (missing.length > 0) {
      problems.push(`${label}: ${missing.map(item => `"${item}"`).join(" and ")} ${missing.length === 1 ? "is" : "are"} not on this pedal.`);
      continue;
    }
    complete[name] = chosen;
  }
  if (complete.bluetooth_pairing && complete.wifi_toggle
      && samePair(complete.bluetooth_pairing, complete.wifi_toggle)) {
    problems.push(`${SHORTCUT_LABELS.bluetooth_pairing} and ${SHORTCUT_LABELS.wifi_toggle} use the same two switches. Choose a different pair for one of them.`);
  }
  return problems;
}
