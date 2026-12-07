# Starter layout

The starter layout sets a Kemper profile up in one step. You say how many banks you use and what each switch does, once. Bosun then makes a patch for every rig of those banks, with the same switches in each. It is the short way from a new profile to a pedal that follows your Kemper.

![The Starter layout window: Banks you use is 3; the top row of switches has Effect A, Effect B, Effect C, Effect D and Bank up/down; the bottom row has Rig 1 to Rig 5; and below, the line that says it creates 15 patches](images/starter-layout.png "The Starter layout window of the app, with a simulated pedal.")

## Where it is

Open **Patches** and press **Starter layout…**. On a profile that has no patches yet, the page also offers it in a box above the grid.

The starter layout is there for a **Kemper Player** profile, and for the **Kemper PROFILER** profile in Performance mode ([Kemper Head, Rack and Stage](kemper-profiler.md)). It is not there for a PROFILER in Browse mode, whose MIDI programs you give to rigs on the Kemper, and not for a Generic MIDI profile: make their patches by hand ([patches](patches.md)).

## Use it

1. Open **Patches** and press **Starter layout…**.
2. Under **Banks you use**, type how many banks of your Kemper you play. A bank has five rigs.
3. Under **What each switch does**, keep what is offered, or choose for each switch from the list below.
4. Read the line that says how many patches it creates, and press **Create layout**.
5. The app writes the patches one after the other and saves each of them. Then the **Patches** grid shows them, and the pedal is on the first one.

![Three steps: the Patches page without patches and the box that offers the starter layout, the Starter layout window with three banks, and the grid with fifteen patches from Rig 1-1 to Rig 3-5](images/starter-layout-steps.gif "The starter layout in three pictures, in the app with a simulated pedal: no patches yet, the window, fifteen patches.")

## What a switch can do

| Choice | What the switch does |
| --- | --- |
| **Rig 1** to **Rig 5** | Loads that rig of the bank you are in. Its light has the colour of the bank, bright on the rig that plays. |
| **Effect A**, **B**, **C**, **D**, **X**, **Mod**, **Delay**, **Reverb** | Turns that effect slot of the Kemper on with one press and off with the next. The light shows which it is. |
| **Bank up/down** | A press goes to the next bank, a long hold to the one before. |
| **Bank up**, **Bank down** | One switch for each direction. |
| **Tuner** | Turns the tuner on, and off again with the next press. |
| **Tap tempo** | You tap the tempo with your foot. |
| **Nothing** | The switch is left free. |

What is offered at first:

| Pedal | Top row | Bottom row |
| --- | --- | --- |
| MIDI Captain, 10 switches | 1, 2, 3, 4: effects A, B, C, D. UP: bank up/down | A, B, C, D, DOWN: rigs 1 to 5 |
| [MIDI Captain Mini 6](mini6.md) | 1, 2: rigs 4 and 5. 3: bank up/down | A, B, C: rigs 1 to 3 |

**Suggested layout** puts that back. The tuner is not in it, because five rigs, four effects and the bank switch use all ten switches: choose **Tuner** for a switch if you want it under your foot. Stage and the Kemper itself open the tuner too ([tuner](stage-tuner.md)).

## What you get

- **A patch for every rig**, named `Rig 1-1`, `Rig 1-2` and so on: the bank, then the rig. Each loads its own rig when you step on it.
- **The Kemper's rig names where you play.** Once the Kemper tells Bosun the name of the rig, the Captain's screen and Stage show that name, not `Rig 1-1`. This needs a connection in both directions ([choose your setup](choose-your-setup.md)).
- **The rig switches in Settings.** They are the **Preset navigation row** ([banks and rig switches](banks.md#switches-that-load-a-rig)). Nothing else in **Settings** is changed.

## Run it again

The starter layout never takes a patch away, so you can run it as often as you like.

- **More banks:** type the larger number and press **Create layout**. Only the patches that are missing are made.
- **Patches that exist** are kept as they are. If you tick **Give the existing patches these switches too**, their switches are replaced by the ones you chose here; their names, their colours and what they send on enter stay. A patch that sent nothing on enter gets its rig.
- **Your choice of switches** is remembered by the app on this computer or phone, for the next time.
- **If it stops before the end**, for example because the cable came out, the window says how many patches it wrote. Those are saved. Connect again and run it once more: it goes on where it stopped.

## Change it afterwards

Every patch is an ordinary patch: open it in the **Editor** and change its name, its colour or a switch ([footswitches](footswitches.md)).

To change one switch in every bank, there are two ways:

- Run the starter layout again with the new choice and the box **Give the existing patches these switches too** ticked.
- Or close the lock of a column first, then change the patch ([the same switches in every bank](patches.md#the-same-switches-in-every-bank)). A locked column copies the whole patch to the other banks, its name too.

::: tried With a simulated pedal, and with the firmware built for a computer
On 7 December 2026 the starter layout was run in the app with a simulated pedal. What the app writes for two banks was also given once to Bosun's firmware built to run on a computer, for a Kemper Player profile and for a PROFILER profile in Performance mode: there the rig switches, an effect switch and the bank switch sent the MIDI they should. That trial is not one of the project's automatic tests. The starter layout was not tried with a real Captain and a real Kemper.
:::

## Where to go next

- [Patches](patches.md) and [footswitches](footswitches.md).
- [Banks and rig switches](banks.md).
- [Stage](stage.md), to play.
