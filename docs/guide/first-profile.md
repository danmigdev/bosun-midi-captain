# Your first profile

A profile holds everything Bosun knows about one device: its patches, its switches and its settings. A new pedal has none. This page makes the first one and takes you to your first patches.

## 1. Make the profile

1. Connect the Captain in the app. On a pedal without a profile the app opens **Welcome to Bosun**: press **Get started**.
2. Under **Target device**, choose **Kemper Player**, **Kemper PROFILER - Head / Rack / Stage (experimental)** or a Generic MIDI profile.
3. Type a **Profile name**, such as `Live`. The **Profile id** fills itself in.
4. Choose a **Colour** if you want one, and press **Create profile**.
5. The app makes the profile and switches the pedal to it: **the pedal restarts**, and the app connects again by itself. It says **You're all set**.
6. Press **Open Bosun**. The profile menu in the top bar shows your profile's name, and **Home** shows it under **Active profile**.

![Four steps: Welcome to Bosun, the form with Kemper Player and the name Live, You're all set with the pedal restarting into the profile, and Home with Live as the active profile](images/first-profile-steps.gif "The first profile in four pictures, in the app with a simulated pedal: the welcome, the profile, done, Home.")

If **You're all set** says that the pedal did not switch to the profile, open the profile menu in the top bar and click the profile there ([profiles](profiles.md)).

::: note For Head, Rack and Stage
With the PROFILER profile the form also asks for the **Hardware generation** and the **Mode set on the Kemper**. Choose what your Kemper has and is set to: Bosun does not find them out by itself. See [Kemper Head, Rack and Stage](kemper-profiler.md).
:::

## 2. Make your patches

A patch is what the Captain does on one rig: which rig it loads, and what each switch does there. A new profile has none.

### All at once, on a Kemper profile

1. Open **Patches** and press **Starter layout…**. The last step of the welcome says so too.
2. Type how many banks you use, and keep or change what each switch does.
3. Press **Create layout**.

Bosun makes a patch for every rig of those banks: the bottom row of switches loads the rigs, the top row turns effects on and off, and one switch changes bank. More in [starter layout](starter-layout.md).

### One at a time

1. Open **Patches** and press **+ New patch**.
2. Give it a name in **Patch name**. On a Kemper profile, **Read current rig** takes the name of the rig that is loaded on the Kemper right now.
3. Set up its switches by hand ([footswitches](footswitches.md)) or with a recipe ([quick setup](quick-setup.md)).
4. Press **Save**.

On a Kemper Player profile, and on a PROFILER profile in Performance mode, a new patch loads the rig of its own place when you step on it: the patch at bank 2, slot 3 loads rig 3 of bank 2.

More in [patches](patches.md). To jump between the rigs of a bank with the bottom row of switches, see [banks and rig switches](banks.md).

## 3. Check the result

Move the Captain to its place in [your setup](choose-your-setup.md) and try it:

1. Press a switch that loads a rig. The Kemper changes rig, and the Captain's screen follows.
2. Switch an effect on and off.
3. If your setup has Stage, look at it: it follows too.

With Android or a computer between the Captain and a Kemper on USB, the top bar must say **Bridge ON** ([ways to connect](connections.md#the-midi-bridge)).

## Where to go next

- [The app at a glance](the-app.md).
- [Stage](stage.md), to play.
- [Backups](backup.md), once your profile is worth keeping.
