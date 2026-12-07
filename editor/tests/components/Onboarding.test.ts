import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/svelte";
import Onboarding from "../../src/components/Onboarding.svelte";

const created = vi.hoisted(() => ({ createConfiguredProfile: vi.fn(async () => {}), activateProfile: vi.fn(async () => {}) }));
vi.mock("../../src/lib/create-profile", async (original) => ({
  ...await original<typeof import("../../src/lib/create-profile")>(), ...created,
}));
vi.mock("@tauri-apps/api/core", () => ({ invoke: vi.fn() }));
vi.mock("@tauri-apps/api/event", () => ({ listen: vi.fn(async () => () => {}) }));
beforeEach(() => { vi.clearAllMocks(); localStorage.clear(); });

async function openProfileStep() {
  render(Onboarding, { connected: true, hasActiveProfile: false, manifest: null, onClose: vi.fn() });
  await fireEvent.click(screen.getByRole("button", { name: "Get started" }));
  return {
    name: screen.getByPlaceholderText("e.g. Live rig") as HTMLInputElement,
    id: screen.getByPlaceholderText("auto from name") as HTMLInputElement,
  };
}

describe("Onboarding profile form", () => {
  it("derives the id from the whole name as it is typed", async () => {
    const { name, id } = await openProfileStep();
    for (const value of ["L", "Li", "Live", "Live ", "Live r", "Live rig"]) {
      await fireEvent.input(name, { target: { value } });
    }
    expect(id.value).toBe("live-rig");
    await fireEvent.input(name, { target: { value: "Live" } });
    expect(id.value).toBe("live");
  });

  it("keeps an id the user typed and creates the profile with it", async () => {
    const { name, id } = await openProfileStep();
    await fireEvent.input(name, { target: { value: "Live" } });
    await fireEvent.input(id, { target: { value: "stage-a" } });
    await fireEvent.input(name, { target: { value: "Live rig" } });
    expect(id.value).toBe("stage-a");
    await fireEvent.click(screen.getByRole("button", { name: /Create/ }));
    await waitFor(() => expect(created.createConfiguredProfile).toHaveBeenCalled());
    expect(created.createConfiguredProfile).toHaveBeenCalledWith(
      "stage-a", "Live rig", expect.any(String), expect.any(String), expect.anything());
  });
});

describe("Onboarding first profile", () => {
  async function createLive() {
    const { name } = await openProfileStep();
    await fireEvent.input(name, { target: { value: "Live" } });
    await fireEvent.click(screen.getByRole("button", { name: /Create/ }));
  }

  it("switches the pedal to the profile it made, after making it", async () => {
    await createLive();
    await screen.findByRole("heading", { name: "You're all set" });
    expect(created.activateProfile).toHaveBeenCalledExactlyOnceWith("live");
    expect(created.createConfiguredProfile.mock.invocationCallOrder[0])
      .toBeLessThan(created.activateProfile.mock.invocationCallOrder[0]);
    expect(screen.getByText(/The pedal restarts with/)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says where to choose the profile when the pedal refuses the switch", async () => {
    created.activateProfile.mockRejectedValueOnce(new Error("error: busy"));
    await createLive();
    await screen.findByRole("heading", { name: "You're all set" });
    expect(screen.getByRole("alert")).toHaveTextContent("Live was created, but the pedal did not switch to it. Choose it in the profile menu at the top.");
    expect(screen.queryByText(/The pedal restarts with/)).toBeNull();
  });

  it("does not switch, and stays on the form, when the profile could not be made", async () => {
    created.createConfiguredProfile.mockRejectedValueOnce(new Error("already exists"));
    await createLive();
    expect(await screen.findByText(/already exists/)).toBeInTheDocument();
    expect(created.activateProfile).not.toHaveBeenCalled();
    expect(screen.queryByRole("heading", { name: "You're all set" })).toBeNull();
    expect(screen.getByRole("button", { name: /Create/ })).not.toBeDisabled();
  });
});

describe("Onboarding last step", () => {
  const channel = { type: "int" as const, min: 1, max: 16, default: 1 };
  const manifest = {
    core_messages: {},
    plugins: {
      kemper_player: { label: "Kemper Player", version: "1", messages: { kemper_rig: {
        label: "Select Rig",
        params: { bank: { type: "int" as const, min: 1, max: 25, default: 1 }, rig: { type: "int" as const, min: 1, max: 5, default: 1 }, channel },
      } } },
    },
  };

  async function createWith(kind: string) {
    render(Onboarding, { connected: true, hasActiveProfile: false, manifest, onClose: vi.fn() });
    await fireEvent.click(screen.getByRole("button", { name: "Get started" }));
    await fireEvent.change(screen.getByLabelText("Target device"), { target: { value: kind } });
    await fireEvent.input(screen.getByPlaceholderText("e.g. Live rig"), { target: { value: "Live" } });
    await fireEvent.click(screen.getByRole("button", { name: /Create/ }));
    await screen.findByRole("heading", { name: "You're all set" });
  }

  it("points a Kemper profile at the starter layout", async () => {
    await createWith("kemper_player");
    expect(created.createConfiguredProfile).toHaveBeenCalledWith("live", "Live", "kemper_player", expect.any(String), expect.anything());
    expect(screen.getByText(/it sets up your rigs, banks and effect switches in one step/)).toBeInTheDocument();
    expect(screen.queryByText(/jump\s+straight to/)).toBeNull();
  });

  it("keeps the general way on for a profile without rigs to select", async () => {
    await createWith("other");
    expect(screen.queryByText(/Starter layout/)).toBeNull();
    expect(screen.getByText(/jump\s+straight to/)).toBeInTheDocument();
  });
});
