# Quick setup

Quick setup does the common jobs for you. You say which switches to use, and Bosun writes what they send: you do not need to know a MIDI message. It is the second tab of the **Editor**, and it works on the patch that is open.

![The Quick setup tab: Preset preview, Bank up / down, Setlist next / previous, Toggle tuner and Tap tempo, each with a line that says what it does](images/quick-setup.png "The Quick setup tab of the Editor in the app, with a simulated pedal.")

## Use a recipe

1. Open a patch and choose the **Quick setup** tab.
2. Click a recipe to open it.
3. Choose a switch for each part of it. A switch that is in use in this patch says **(in use)**: choosing it replaces what it did.
4. The **Preview** line shows what will be made. Press **Apply**.
5. The app goes back to the **Switches** tab and shows the result. Press **Save**.

![Three steps: the list of recipes, Tap tempo open with switch 4 chosen, and the Switches tab where switch 4 now says Tap](images/quick-setup-steps.gif "A recipe in three pictures, in the app with a simulated pedal: the recipes, Tap tempo on switch 4, applied.")

A recipe changes the open patch only. For rig, effect and bank switches in all patches of a Kemper profile at once, use the [starter layout](starter-layout.md). To have the same switch in every bank, close the [lock of its column](patches.md#the-same-switches-in-every-bank) first, or apply the recipe in each patch.

## The recipes

| Recipe | Switches it asks for | What you get |
| --- | --- | --- |
| **Preset preview** | **Scroll up**, **Scroll down**, **Confirm (load)** and, if you want, **Cancel** | You scroll through patches on the Captain's screen without loading them, then load the one you want or go back. Nothing is sent for the patches you pass. |
| **Bank up / down** | **Bank up**, **Bank down** | One switch to the next bank, one to the bank before. |
| **Setlist next / previous** | **Next song**, **Previous song** | You walk your [setlist](setlists.md) in song order, wherever its patches are in the grid. |
| **Toggle tuner** | **Tuner switch** | One switch that turns the tuner on, and off again with the next press. |
| **Tap tempo** | **Tap switch** | You tap the tempo with your foot. |

**Toggle tuner** and **Tap tempo** are offered when the active profile's device has them, as a Kemper profile does.

How long the preview waits before it decides by itself, and what it does then, is in **Settings**, **Preset preview** ([banks and rig switches](banks.md#look-before-you-load)).

## Where to go next

- [Footswitches](footswitches.md), to change by hand what a recipe made.
- [Setlists](setlists.md).
