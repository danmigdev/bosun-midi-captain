# Banks and rig switches

A bank is a row of rigs. This page sets how many rigs a bank has and how many banks you step through, gives switches the job of loading a rig, and shows the ways to change bank with your feet. All of it is in **Settings**, for the active profile.

## How many rigs and banks

1. Open **Settings**, **Banks**.
2. Set **Rigs per bank**, from 1 to 10. Use 5 for a Kemper Player, or what your device has.
3. Set **Number of banks**, from 1 to 125: the banks you step through with your feet and in Stage.
4. Press **Save settings**.

![The Banks part of Settings: Number of banks 3, and Rigs per bank 5](images/settings-banks.png "The Banks part of Settings in the app, with a simulated pedal.")

What follows from it:

- The **Patches** grid has as many columns as rigs per bank, and **+ New patch** offers the first free place. With three rigs per bank, after `01/01`, `01/02` and `01/03` it offers `02/01`.
- Bank up and bank down go through banks 1 to the number you set, and start again at the other end. With two banks in use, bank up goes 1, 2, 1. Banks without a patch are passed over.
- The same goes for the **+** and **−** of [Stage](stage-banks.md) and its bank grid, on a Raspberry Pi display too.

Making either number smaller does not move, delete or hide a patch. The patches above the new numbers stay in the editor; they only get no new free places beside them. A profile that never had these settings has five rigs per bank and all 125 banks.

::: note For a Generic MIDI profile
These two numbers describe the layout in Bosun. They do not change what a patch sends: put the Program Change of each preset, and the Bank Select if your device needs it, in the patch's **On enter** ([footswitches](footswitches.md)).
:::

## Switches that load a rig

With the **Preset navigation row** a switch loads a rig of the current bank, in every patch, without a binding in each one. The [starter layout](starter-layout.md) fills this row for you.

1. Open **Settings**, **Preset navigation row**.
2. Beside each switch that should load a rig, type the number of the slot. Leave the others empty.
3. Press **Save settings**.

![The Preset navigation row part of Settings: the switches A, B, C, D and DOWN have the slots 1 to 5, the others are unmapped](images/settings-navigation.png "The Preset navigation row part of Settings in the app, with a simulated pedal: the bottom row loads rigs 1 to 5.")

- The switch's light has the colour of the bank: bright on the rig that plays, dim on the others.
- Stage shows the rig's name on that tile.
- A patch that gives the same switch its own action wins: the row is used only where the patch leaves the switch `unbound`. A switch that is bound to an action that sends nothing counts as bound: if a rig switch does nothing in a patch, open that switch in the Editor and press **Unbind switch**.
- The rig is loaded only where that slot of the bank has a patch.

## Change bank with your feet

Three ways, to use alone or together:

- **Two switches:** the [quick setup](quick-setup.md) recipe **Bank up / down**.
- **A long hold:** in **Settings**, **Global long-press**, choose a switch under **Bank up: hold this switch** and one under **Bank down: hold this switch**. It holds in every patch, unless a patch gives that switch its own long press.
- **In Stage:** **+**, **−** and the bank grid ([changing bank](stage-banks.md)).

![The Global long-press part of Settings: a list for bank up and a list for bank down, both on none](images/settings-long-press.png "The Global long-press part of Settings in the app, with a simulated pedal.")

## Look before you load {#look-before-you-load}

With the recipe **Preset preview** you scroll through patches on the Captain's screen without loading them, and nothing is sent for the patches you pass. In **Settings**, **Preset preview** you choose how long the preview waits when you stop scrolling (**Auto-resolve after (ms)**), and what it does then (**When it auto-resolves**).

![The Preset preview part of Settings: auto-resolve after 1500 milliseconds, and then load the previewed patch](images/settings-preview.png "The Preset preview part of Settings in the app, with a simulated pedal.")

## Where to go next

- [Patches](patches.md).
- [Changing bank](stage-banks.md) in Stage.
