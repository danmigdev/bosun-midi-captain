import { beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import NetworkConnection from "../../src/components/NetworkConnection.svelte";
import type { BluetoothDevice, DiscoveredHub } from "../../src/lib/protocol";

const { discoverHubs, listBluetoothDevices, openBluetoothSettings } = vi.hoisted(() => ({
  discoverHubs: vi.fn(), listBluetoothDevices: vi.fn(), openBluetoothSettings: vi.fn(),
}));
vi.mock("../../src/lib/protocol", () => ({ discoverHubs, listBluetoothDevices, openBluetoothSettings }));

const studio = { name: "Studio Raspberry Pi", host: "192.168.1.72", tcp_port: 9876 };
const stage = { name: "Stage Raspberry Pi", host: "192.168.1.73", tcp_port: 9000 };

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((ok, fail) => { resolve = ok; reject = fail; });
  return { promise, resolve, reject };
}

beforeEach(() => {
  discoverHubs.mockReset().mockResolvedValue([]);
  listBluetoothDevices.mockReset().mockResolvedValue([]);
  openBluetoothSettings.mockReset().mockResolvedValue(undefined);
});

const piHub: BluetoothDevice = { address: "B8:27:EB:00:00:01", name: "bosun", bosun: true };
const headphones: BluetoothDevice = { address: "11:22:33:44:55:66", name: "Headphones", bosun: false };

describe("NetworkConnection", () => {
  it("keeps USB as the default and discovers once on each visit to network mode", async () => {
    render(NetworkConnection);
    expect(screen.getByRole("button", { name: "USB", exact: true })).toHaveAttribute("aria-pressed", "true");
    expect(discoverHubs).not.toHaveBeenCalled();
    expect(screen.queryByLabelText("IP address or hostname")).not.toBeInTheDocument();

    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (network)" }));
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledOnce());
    await fireEvent.input(screen.getByLabelText("IP address or hostname"), { target: { value: "bosun-hub.local" } });
    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (network)" }));
    expect(discoverHubs).toHaveBeenCalledOnce();

    await fireEvent.click(screen.getByRole("button", { name: "USB", exact: true }));
    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (network)" }));
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledTimes(2));
    expect(discoverHubs).toHaveBeenLastCalledWith("bosun-hub.local");
    expect(screen.getByLabelText("IP address or hostname")).toHaveValue("bosun-hub.local");
  });

  it("uses the saved address as a hint and selects a discovered hub without connecting", async () => {
    discoverHubs.mockResolvedValue([studio, stage]);
    render(NetworkConnection, { mode: "network", host: "  previous.local  ", port: "1234" });
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledWith("previous.local"));
    const hub = await screen.findByRole("button", { name: "Stage Raspberry Pi 192.168.1.73:9000" });
    expect(screen.getByLabelText("IP address or hostname")).toHaveValue("  previous.local  ");
    await fireEvent.click(hub);
    expect(screen.getByLabelText("IP address or hostname")).toHaveValue(stage.host);
    expect(screen.getByLabelText("Port")).toHaveValue("9000");
    expect(hub).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" })).toHaveAttribute("aria-pressed", "false");
    expect(hub).toHaveAttribute("type", "button");
  });

  it("allows manual input during discovery and never overwrites it when results arrive", async () => {
    const pending = deferred<DiscoveredHub[]>();
    discoverHubs.mockReturnValue(pending.promise);
    render(NetworkConnection, { mode: "network" });
    expect(await screen.findByRole("button", { name: "Searching…" })).toBeDisabled();
    const host = screen.getByLabelText("IP address or hostname");
    const port = screen.getByLabelText("Port");
    expect(host).toBeEnabled();
    expect(port).toBeEnabled();
    await fireEvent.input(host, { target: { value: "192.168.1.99" } });
    await fireEvent.input(port, { target: { value: "9999" } });
    pending.resolve([studio]);
    await screen.findByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" });
    expect(host).toHaveValue("192.168.1.99");
    expect(port).toHaveValue("9999");
    expect(discoverHubs).toHaveBeenCalledOnce();
  });

  it("keeps manual entry available after no results and allows a discovery retry", async () => {
    render(NetworkConnection, { mode: "network" });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("No Raspberry Pi found. Enter its address manually"));
    expect(screen.getByLabelText("IP address or hostname")).toBeEnabled();
    discoverHubs.mockResolvedValue([studio]);
    await fireEvent.click(screen.getByRole("button", { name: "Find Raspberry Pi" }));
    await screen.findByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" });
    expect(discoverHubs).toHaveBeenCalledTimes(2);
    expect(screen.getByRole("status")).toHaveTextContent("1 Raspberry Pi found");
  });

  it("shows search errors with manual fallback, and clears the error on retry", async () => {
    discoverHubs.mockRejectedValue(new Error("Network unavailable"));
    render(NetworkConnection, { mode: "network" });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Search unavailable: Error: Network unavailable"));
    expect(screen.getByRole("status")).toHaveTextContent("Enter the Raspberry Pi address manually");
    expect(screen.getByLabelText("IP address or hostname")).toBeEnabled();
    discoverHubs.mockResolvedValue([studio]);
    await fireEvent.click(screen.getByRole("button", { name: "Find Raspberry Pi" }));
    await screen.findByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" });
    expect(screen.getByRole("status")).not.toHaveTextContent("unavailable");
  });

  it.each(["resolve", "reject"] as const)("ignores a stale search %s after leaving and returning to network mode", async (finish) => {
    const oldSearch = deferred<DiscoveredHub[]>();
    const newSearch = deferred<DiscoveredHub[]>();
    discoverHubs.mockReturnValueOnce(oldSearch.promise).mockReturnValueOnce(newSearch.promise);
    render(NetworkConnection, { mode: "network" });
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledOnce());
    await fireEvent.click(screen.getByRole("button", { name: "USB", exact: true }));
    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (network)" }));
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledTimes(2));
    if (finish === "resolve") oldSearch.resolve([studio]);
    else oldSearch.reject(new Error("Old failure"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Searching the local network"));
    expect(screen.queryByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).not.toHaveTextContent("Old failure");
    newSearch.resolve([stage]);
    await screen.findByRole("button", { name: "Stage Raspberry Pi 192.168.1.73:9000" });
    expect(screen.queryByText("Studio Raspberry Pi")).not.toBeInTheDocument();
  });

  it("does not start discovery while connecting and starts once when available", async () => {
    const view = render(NetworkConnection, { mode: "network", busy: true });
    expect(discoverHubs).not.toHaveBeenCalled();
    for (const button of screen.getAllByRole("button")) expect(button).toBeDisabled();
    expect(screen.getByLabelText("IP address or hostname")).toBeDisabled();
    expect(screen.getByLabelText("Port")).toBeDisabled();
    await view.rerender({ busy: false });
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledOnce());
    await view.rerender({ busy: true });
    await view.rerender({ busy: false });
    expect(discoverHubs).toHaveBeenCalledOnce();
  });

  it("disables discovered hub selection while connecting", async () => {
    discoverHubs.mockResolvedValue([studio]);
    const view = render(NetworkConnection, { mode: "network" });
    const hub = await screen.findByRole("button", { name: "Studio Raspberry Pi 192.168.1.72:9876" });
    await view.rerender({ busy: true });
    expect(hub).toBeDisabled();
    expect(screen.getByRole("button", { name: "Find Raspberry Pi" })).toBeDisabled();
  });

  it("ignores a reply after unmount without leaking results into a new component", async () => {
    const pending = deferred<DiscoveredHub[]>();
    discoverHubs.mockReturnValueOnce(pending.promise).mockResolvedValueOnce([stage]);
    const oldView = render(NetworkConnection, { mode: "network" });
    await waitFor(() => expect(discoverHubs).toHaveBeenCalledOnce());
    oldView.unmount();
    render(NetworkConnection, { mode: "network" });
    pending.resolve([studio]);
    await screen.findByRole("button", { name: "Stage Raspberry Pi 192.168.1.73:9000" });
    expect(screen.queryByText("Studio Raspberry Pi")).not.toBeInTheDocument();
  });
});

describe("NetworkConnection over Bluetooth", () => {
  it("offers Bluetooth only where the app supports it", async () => {
    render(NetworkConnection);
    expect(screen.queryByRole("button", { name: "Raspberry Pi (Bluetooth)" })).not.toBeInTheDocument();
    cleanup();
    render(NetworkConnection, { bluetooth: true });
    expect(screen.getByRole("button", { name: "Raspberry Pi (Bluetooth)" })).toHaveAttribute("aria-pressed", "false");
    expect(listBluetoothDevices).not.toHaveBeenCalled();
  });

  it("lists paired devices once per visit and selects one without connecting", async () => {
    listBluetoothDevices.mockResolvedValue([piHub, headphones]);
    const view = render(NetworkConnection, { bluetooth: true });
    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (Bluetooth)" }));
    const pi = await screen.findByRole("button", { name: "bosun Bosun hub" });
    expect(screen.getByRole("button", { name: "Headphones 11:22:33:44:55:66" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Select the Raspberry Pi, then connect.");
    await fireEvent.click(pi);
    expect(pi).toHaveAttribute("aria-pressed", "true");
    expect(listBluetoothDevices).toHaveBeenCalledOnce();
    expect(discoverHubs).not.toHaveBeenCalled();

    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (network)" }));
    await fireEvent.click(screen.getByRole("button", { name: "Raspberry Pi (Bluetooth)" }));
    await waitFor(() => expect(listBluetoothDevices).toHaveBeenCalledTimes(2));
    expect(await screen.findByRole("button", { name: "bosun Bosun hub" })).toHaveAttribute("aria-pressed", "true");
    view.unmount();
  });

  it("binds the chosen device's address and name", async () => {
    listBluetoothDevices.mockResolvedValue([headphones, piHub]);
    const chosen = { address: "", name: "" };
    render(NetworkConnection, {
      mode: "bluetooth", bluetooth: true,
      get btAddress() { return chosen.address; }, set btAddress(value: string) { chosen.address = value; },
      get btName() { return chosen.name; }, set btName(value: string) { chosen.name = value; },
    });
    await fireEvent.click(await screen.findByRole("button", { name: "bosun Bosun hub" }));
    expect(chosen).toEqual({ address: piHub.address, name: "bosun" });
  });

  it("shows the native message for a failure, then lists after Refresh", async () => {
    listBluetoothDevices.mockRejectedValueOnce("Turn on Bluetooth, then try again.");
    render(NetworkConnection, { mode: "bluetooth", bluetooth: true });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Turn on Bluetooth, then try again."));
    expect(screen.getByRole("status")).not.toHaveTextContent("Error");
    listBluetoothDevices.mockResolvedValue([piHub]);
    await fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    await screen.findByRole("button", { name: "bosun Bosun hub" });
    expect(screen.getByRole("status")).not.toHaveTextContent("Turn on Bluetooth");
  });

  it("guides pairing when nothing is paired, and opens Bluetooth settings", async () => {
    render(NetworkConnection, { mode: "bluetooth", bluetooth: true });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("No paired devices"));
    await fireEvent.click(screen.getByRole("button", { name: "Bluetooth settings" }));
    expect(openBluetoothSettings).toHaveBeenCalledOnce();
  });

  it("lists again when the app returns from Android's settings", async () => {
    render(NetworkConnection, { mode: "bluetooth", bluetooth: true });
    await waitFor(() => expect(listBluetoothDevices).toHaveBeenCalledOnce());
    listBluetoothDevices.mockResolvedValue([piHub]);
    document.dispatchEvent(new Event("visibilitychange"));
    await screen.findByRole("button", { name: "bosun Bosun hub" });
    expect(listBluetoothDevices).toHaveBeenCalledTimes(2);
  });

  it("says when the saved Raspberry Pi is no longer paired", async () => {
    listBluetoothDevices.mockResolvedValue([headphones]);
    render(NetworkConnection, { mode: "bluetooth", bluetooth: true, btAddress: piHub.address, btName: "bosun" });
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("bosun is no longer paired"));
  });

  it("does not list while connecting, and disables the device list", async () => {
    listBluetoothDevices.mockResolvedValue([piHub]);
    const view = render(NetworkConnection, { mode: "bluetooth", bluetooth: true, busy: true });
    expect(listBluetoothDevices).not.toHaveBeenCalled();
    await view.rerender({ busy: false });
    const pi = await screen.findByRole("button", { name: "bosun Bosun hub" });
    await view.rerender({ busy: true });
    expect(pi).toBeDisabled();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Bluetooth settings" })).toBeDisabled();
  });
});
