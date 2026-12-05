// The Pi's radios for Stage's status icons (src/lib/hub-radios.ts): parsing
// the hub's frames and HUB_INFO replies, the icons' accessible names and the
// App's quiet HUB_INFO query.
import { describe, expect, it, vi } from "vitest";
import {
  bluetoothLabel, NO_RADIOS, pairingMinutes, parseHubBluetooth, parseHubRadios, parseHubWifi,
  queryHubRadios, sameHubBluetooth, sameHubWifi, wifiLabel,
} from "../src/lib/hub-radios";

describe("hub radios", () => {
  it("parses Bluetooth leniently: present means ready, odd counts read as none", () => {
    expect(parseHubBluetooth({ pairing: 300, clients: 1 })).toEqual({ pairing: 300, clients: 1 });
    expect(parseHubBluetooth({ pairing: 12.7, clients: 2.2 })).toEqual({ pairing: 12, clients: 2 });
    expect(parseHubBluetooth({})).toEqual({ pairing: 0, clients: 0 });
    expect(parseHubBluetooth({ pairing: -5, clients: "2" })).toEqual({ pairing: 0, clients: 0 });
    expect(parseHubBluetooth({ pairing: Infinity, clients: NaN })).toEqual({ pairing: 0, clients: 0 });
    for (const value of [undefined, null, true, "on", 3, [1, 2]]) expect(parseHubBluetooth(value)).toBeNull();
  });

  it("parses only a Wi-Fi mode Stage can draw", () => {
    expect(parseHubWifi({ mode: "hotspot", ssid: "Bosun-RPi3" })).toEqual({ mode: "hotspot", ssid: "Bosun-RPi3", clients: 0 });
    // Sessions through the Pi's Wi-Fi; an older hub sends none.
    expect(parseHubWifi({ mode: "hotspot", ssid: "S", clients: 2 })).toEqual({ mode: "hotspot", ssid: "S", clients: 2 });
    expect(parseHubWifi({ mode: "hotspot", ssid: "S", clients: -1 })?.clients).toBe(0);
    expect(parseHubWifi({ mode: "hotspot", ssid: "S", clients: "3" })?.clients).toBe(0);
    expect(parseHubWifi({ mode: "client", ssid: "HomeNet" })).toEqual({ mode: "client", ssid: "HomeNet", clients: 0 });
    expect(parseHubWifi({ mode: "client", ssid: "" })).toEqual({ mode: "client", ssid: null, clients: 0 });
    expect(parseHubWifi({ mode: "client", ssid: 7 })).toEqual({ mode: "client", ssid: null, clients: 0 });
    expect(parseHubWifi({ mode: "client" })).toEqual({ mode: "client", ssid: null, clients: 0 });
    for (const value of [{ mode: "off" }, { mode: "bridge", ssid: "x" }, {}, null, undefined, "hotspot", []]) {
      expect(parseHubWifi(value)).toBeNull();
    }
    // Nothing but the two fields survives, whatever else a frame carries.
    expect(parseHubWifi({ mode: "client", ssid: "HomeNet", password: "secret-pass-1" }))
      .toEqual({ mode: "client", ssid: "HomeNet", clients: 0 });
  });

  it("reads both from a HUB frame or a HUB_INFO reply", () => {
    expect(parseHubRadios({ type: "HUB", link: "down", bluetooth: { pairing: 0, clients: 0 } }))
      .toEqual({ bluetooth: { pairing: 0, clients: 0 }, wifi: null });
    expect(parseHubRadios({ type: "HUB_INFO", bluetooth: null, wifi: { mode: "hotspot", ssid: "S" } }))
      .toEqual({ bluetooth: null, wifi: { mode: "hotspot", ssid: "S", clients: 0 } });
    expect(parseHubRadios(null)).toEqual(NO_RADIOS);
  });

  it("compares by value", () => {
    expect(sameHubBluetooth(null, null)).toBe(true);
    expect(sameHubBluetooth({ pairing: 1, clients: 0 }, { pairing: 1, clients: 0 })).toBe(true);
    expect(sameHubBluetooth({ pairing: 1, clients: 0 }, { pairing: 0, clients: 0 })).toBe(false);
    expect(sameHubBluetooth({ pairing: 1, clients: 0 }, null)).toBe(false);
    expect(sameHubWifi({ mode: "client", ssid: null, clients: 0 }, { mode: "client", ssid: null, clients: 0 })).toBe(true);
    expect(sameHubWifi({ mode: "client", ssid: "A", clients: 0 }, { mode: "hotspot", ssid: "A", clients: 0 })).toBe(false);
    expect(sameHubWifi(null, { mode: "client", ssid: "A", clients: 0 })).toBe(false);
    expect(sameHubWifi({ mode: "client", ssid: "A", clients: 0 }, { mode: "client", ssid: "A", clients: 1 })).toBe(false);
  });

  it("counts the pairing badge in whole minutes, never 0 while open", () => {
    expect([0, -1, 0.5, 1, 59, 60, 61, 240, 241, 300].map(pairingMinutes))
      .toEqual([0, 0, 1, 1, 1, 1, 2, 4, 5, 5]);
  });

  it("names the icons for screen readers", () => {
    expect(bluetoothLabel({ pairing: 0, clients: 0 }, 0)).toBe("Bluetooth on");
    expect(bluetoothLabel({ pairing: 240, clients: 0 }, 4)).toBe("Bluetooth on, pairing open 4 min");
    expect(bluetoothLabel({ pairing: 0, clients: 1 }, 0)).toBe("Bluetooth on, 1 app connected");
    expect(bluetoothLabel({ pairing: 60, clients: 2 }, 1)).toBe("Bluetooth on, 2 apps connected, pairing open 1 min");
    expect(wifiLabel({ mode: "hotspot", ssid: "Bosun-RPi3", clients: 0 })).toBe("Hotspot Bosun-RPi3");
    expect(wifiLabel({ mode: "hotspot", ssid: null, clients: 0 })).toBe("Hotspot on");
    expect(wifiLabel({ mode: "client", ssid: "HomeNet", clients: 0 })).toBe("Wi-Fi HomeNet");
    expect(wifiLabel({ mode: "client", ssid: null, clients: 0 })).toBe("Wi-Fi connected");
    expect(wifiLabel({ mode: "hotspot", ssid: "Bosun-RPi3", clients: 1 })).toBe("Hotspot Bosun-RPi3, 1 device connected");
    expect(wifiLabel({ mode: "client", ssid: "HomeNet", clients: 2 })).toBe("Wi-Fi HomeNet, 2 devices connected");
  });

  it("asks HUB_INFO and never rejects", async () => {
    const send = vi.fn();
    send.mockResolvedValueOnce({ type: "HUB_INFO", version: "0.8.8", pi_update: true,
      bluetooth: { pairing: 120, clients: 1 }, wifi: { mode: "client", ssid: "HomeNet", clients: 0 } });
    expect(await queryHubRadios(send, "stage-radio-1")).toEqual({
      bluetooth: { pairing: 120, clients: 1 }, wifi: { mode: "client", ssid: "HomeNet", clients: 0 } });
    expect(send).toHaveBeenLastCalledWith({ type: "HUB_INFO", id: "stage-radio-1" }, 4000);

    send.mockResolvedValueOnce({ type: "HUB_INFO", bluetooth: null, wifi: null });
    expect(await queryHubRadios(send, "2")).toEqual(NO_RADIOS);
    // A 0.8.6/0.8.7 hub answers without radios: it cannot report them.
    send.mockResolvedValueOnce({ type: "HUB_INFO", version: "0.8.7", pi_update: true });
    expect(await queryHubRadios(send, "3")).toBeNull();
    // An older hub forwards HUB_INFO to the Captain, which refuses it.
    send.mockRejectedValueOnce(Object.assign(new Error("error: unknown_type"),
      { response: { type: "ERROR", error: "unknown_type", of: "HUB_INFO" } }));
    expect(await queryHubRadios(send, "4")).toBeNull();
    // Anything else only hides the icons for now.
    send.mockRejectedValueOnce(new Error("timeout: HUB_INFO#5"));
    expect(await queryHubRadios(send, "5")).toEqual(NO_RADIOS);
    send.mockRejectedValueOnce(Object.assign(new Error("error: link_down"), { response: { error: "link_down" } }));
    expect(await queryHubRadios(send, "6")).toEqual(NO_RADIOS);
    send.mockResolvedValueOnce({ type: "ACK" });
    expect(await queryHubRadios(send, "7")).toEqual(NO_RADIOS);
  });
});
