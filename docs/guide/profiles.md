# Profiles

A profile keeps the patches and settings of one device or one setup apart from the others. Use one for your Kemper, another for a second device, or one for each band. The pedal plays one profile at a time: the active one.

## See and change the active profile

Press the profile menu in the top bar. It lists the profiles on the pedal; the one marked **ACTIVE** is playing.

![The profile menu: Live, a Kemper Player profile marked ACTIVE, and Rehearsal synth, a Generic MIDI profile, with the button New profile](images/profiles.png "The profile menu of the app, with a simulated pedal that has two profiles.")

To change profile, click another one in the list. **The pedal restarts** with it, and the app connects again by itself. The patches of the other profiles stay as they are.

## Make a profile

1. Open the profile menu and press **+ New profile**.
2. Type a **Name**. The **Profile id** fills itself in; it may have letters, numbers and dashes.
3. Choose the **Target device**:
   - **Kemper Player** for a Player;
   - **Kemper PROFILER - Head / Rack / Stage (experimental)** for the other Kempers ([Kemper Head, Rack and Stage](kemper-profiler.md));
   - **Generic MIDI** for anything else.
4. Choose a **Colour** if you want one, and press **Create**.
5. Click the new profile in the list to play it. The pedal restarts.

![The profile menu with the form of a new profile: the name Acoustic duo, its id, the target device Kemper Player and a row of colours](images/profile-new.png "A new profile being made in the app, with a simulated pedal.")

## Rename or delete

- **Rename:** press the pencil beside the profile, or double-click its name. Type the new name and press Enter.
- **Delete:** press **×** beside a profile that is not active. The active profile has no **×**: change to another one first.

::: warning
Deleting a profile takes its patches and settings with it. [Export a backup](backup.md) first if you may want them back.
:::

## What belongs to a profile

Everything on the **Patches**, **Editor**, **Setlist**, **Screen layout** and **Settings** pages belongs to the active profile: the banks, the rig switches, the expression pedals, the look of the Captain's screen. The [pedal model](mini6.md) does not: it belongs to the pedal.

## Where to go next

- [Starter layout](starter-layout.md), to fill a Kemper profile in one step.
- [Patches](patches.md), to make them one at a time.
- [Backups](backup.md), which save every profile at once.
