import { describe, expect, it, vi } from "vitest";
import {
  isHubEndpoint, networkAddress, readConnectionSettings, saveConnectionSettings,
} from "../src/lib/connection-settings";

const none = { btAddress: "", btName: "" };

describe("network connection settings", () => {
  it("remembers the selected connection and Raspberry address across launches", () => {
    expect(readConnectionSettings()).toEqual({ mode: "usb", host: "", port: "9876", ...none });
    const settings = { mode: "network" as const, host: "192.168.1.91", port: "9876", ...none };
    saveConnectionSettings(settings);
    expect(readConnectionSettings()).toEqual(settings);
    saveConnectionSettings({ ...settings, mode: "usb" });
    expect(readConnectionSettings()).toEqual({ ...settings, mode: "usb" });
  });

  it("recovers from corrupt or inaccessible storage", () => {
    localStorage.setItem("BOSUN_CONNECTION", "not JSON");
    expect(readConnectionSettings().mode).toBe("usb");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("denied"); });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("denied"); });
    expect(() => saveConnectionSettings({ mode: "network", host: "pi.local", port: "9876", ...none })).not.toThrow();
    expect(readConnectionSettings().mode).toBe("usb");
  });

  it("remembers the paired Raspberry Pi chosen for Bluetooth", () => {
    const settings = { mode: "bluetooth" as const, host: "", port: "9876",
      btAddress: "B8:27:EB:00:00:01", btName: "bosun" };
    saveConnectionSettings(settings);
    expect(readConnectionSettings()).toEqual(settings);
    // Settings saved before Bluetooth existed still load.
    localStorage.setItem("BOSUN_CONNECTION", JSON.stringify({ mode: "network", host: "pi.local", port: "9876" }));
    expect(readConnectionSettings()).toEqual({ mode: "network", host: "pi.local", port: "9876", ...none });
  });

  it.each(["b8:27:eb:00:00:01", "B8:27:EB:00:00", "../../etc", 42])(
    "drops a malformed saved Bluetooth address %s with its name", (btAddress) => {
      localStorage.setItem("BOSUN_CONNECTION", JSON.stringify({
        mode: "bluetooth", host: "", port: "9876", btAddress, btName: "bosun" }));
      expect(readConnectionSettings()).toEqual({ mode: "bluetooth", host: "", port: "9876", ...none });
    });

  it("treats network and Bluetooth sessions as going through the Pi hub", () => {
    expect(isHubEndpoint("tcp://pi.local:9876")).toBe(true);
    expect(isHubEndpoint("bt://B8:27:EB:00:00:01")).toBe(true);
    expect(isHubEndpoint("COM7")).toBe(false);
    expect(isHubEndpoint("usb-data")).toBe(false);
    expect(isHubEndpoint("")).toBe(false);
  });

  it.each([
    [" 192.168.1.91 ", "9876", "192.168.1.91:9876"],
    ["bosun-hub.local", " 9877 ", "bosun-hub.local:9877"],
    ["::1", "9876", "[::1]:9876"],
    ["[2001:db8::1]", "9876", "[2001:db8::1]:9876"],
  ])("formats %s and port %s for the native socket", (host, port, expected) => {
    expect(networkAddress(host, port)).toBe(expected);
  });

  it.each([
    ["", "9876"], ["256.1.1.1", "9876"], ["192.168.1", "9876"],
    ["host with spaces", "9876"], ["tcp://pi.local:9876", "9876"],
    ["192.168.1.91:9876", "9876"], ["pi.local/path", "9876"],
    [":::broken", "9876"], ["pi.local", "0"], ["pi.local", "65536"],
    ["pi.local", "1.5"], ["pi.local", "1e3"], ["pi.local", ""],
  ])("rejects invalid endpoint %s / %s before connecting", (host, port) => {
    expect(() => networkAddress(host, port)).toThrow();
  });
});
