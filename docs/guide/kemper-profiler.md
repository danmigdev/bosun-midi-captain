# Kemper Head, Rack and Stage

Bosun works with the whole Kemper family. The Player has its own profile and is tested on hardware. Head, Rack and Stage share one profile, **Kemper PROFILER - Head / Rack / Stage (experimental)**. Experimental means that it was not tried on a real Head, Rack or Stage yet: try every control yourself before you use it on a stage.

## Set it up

1. Use the same release for the Captain, the app and, with a Raspberry Pi, the Pi.
2. Make a [profile](profiles.md) with the target **Kemper PROFILER - Head / Rack / Stage (experimental)**.
3. In **Settings**, set the MIDI **Channel** that your Kemper uses.
4. In **Settings**, in the PROFILER part at the bottom, choose the **Hardware generation**, `MK1` or `MK2`, and the **PROFILER operating mode**, `performance` or `browse`. Set the same mode on the Kemper.
5. Connect MIDI in both directions, so that rig names, effect states and the tuner come back ([choose your setup](choose-your-setup.md#head-rack-or-kemper-stage-with-two-midi-cables)).

![The PROFILER part of Settings: Check Kemper identity, the wah pedal box, the hardware generation MK2 and the operating mode performance](images/settings-profiler.png "The PROFILER part of Settings in the app, with a simulated pedal on a PROFILER profile.")

::: warning
Bosun does not find out the generation by itself, and it does not change the Kemper's mode. Both are yours to set, here and on the Kemper. Without them the profile takes MK1 and Performance.
:::

## Load rigs

| Mode on the Kemper | In a patch's actions | On the Kemper |
| --- | --- | --- |
| Performance | **Select Performance Slot**: a Performance from 1 to 125 and a slot from 1 to 5 | Fill and turn on the slots you use. |
| Browse | **Select Browse MIDI Program**: a program from 0 to 127 | Give MIDI programs to rigs in the Browse pool. Some displays count them from 1 to 128. |

The choice is in the patch's **On enter**, so that stepping on the patch loads its rig ([footswitches](footswitches.md)).

- In Performance mode, a new patch has it there already: the patch at bank 3, slot 2 selects slot 2 of Performance 3. The [starter layout](starter-layout.md) makes the patches of all the Performances you use in one step, with the same switches in each.
- In Browse mode, put **Select Browse MIDI Program** there yourself, with the program that you gave the rig on the Kemper. The starter layout is not offered in Browse mode.
- In Performance mode, a rig that you choose on the Kemper itself is followed by Bosun when a patch for it exists.
- In Browse mode, a change on the Kemper updates the rig name and the effects, and Bosun stays on its patch. If you want Bosun to follow, fill in **Follow external Browse programs** in Settings: which program belongs to which bank and slot.
- **Step Rig / Performance** steps as the mode on the Kemper says.

## What you can control

- **Effect slots, the tuner, Morph, wah and volume** work as with the Player.
- **Fixed effects** (the Kemper's fixed blocks) are offered with `MK2` only, and need a Kemper system that has them. Choosing `MK2` in Bosun adds nothing to the Kemper.
- **Looper:** record and play, stop and erase, trigger, reverse, half speed, cancel overdub and erase. **Tap** presses and lets go in one; use **Press** and **Release** on a momentary switch where the Kemper needs a held button.
- **Tempo:** **Set BPM** and **Tap Tempo**. Turn on the rig's tempo on the Kemper for effects that follow it.

An action that Bosun offers does not put a feature into a Kemper that does not have it. Actions that do not fit the generation and mode you chose are not offered for new bindings; the ones you had stay in the patch, for you to look at or replace.

## Check Kemper identity

**Check Kemper identity** in Settings asks the Kemper who it is and shows the answer as it came. It changes nothing. Bosun cannot read the model, the system version, the generation or the mode out of the answer, so they stay yours to set; and no answer does not mean that the Kemper will not work.

::: tried
Release 0.8.2 was tried with a 10-switch Captain and a Kemper Player, both on a Raspberry Pi by USB. A PROFILER profile was also run against that Player: that tries what the two profiles share, and it is not a test of a PROFILER. No Head, Rack or Stage was connected.
:::

## Where to go next

- [Choose your setup](choose-your-setup.md), for the two MIDI cables.
- [What was tried](tested.md).
