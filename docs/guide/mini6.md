# MIDI Captain Mini 6

Bosun also runs on the PaintAudio MIDI Captain Mini 6, the model with six switches. This is experimental: it follows what the PySwitch community published about the Mini 6, and it was not tried on a real one. If you have a Mini 6, what you find decides when it becomes a supported model.

The 10-switch Captain is not affected: it works as before, and it is what Bosun takes a pedal to be when nothing says otherwise.

## What is different

| | MIDI Captain (10 switches) | MIDI Captain Mini 6 |
| --- | --- | --- |
| Switches | Top row 1, 2, 3, 4, UP; bottom row A, B, C, D, DOWN | Top row 1, 2, 3; bottom row A, B, C |
| Lights | Three for each switch | Three for each switch |
| Screen | The same | The same |
| Jacks for expression pedals | Two | None |

The pedal remembers which model it is. The app, Stage and a Raspberry Pi's display then all draw six switches.

![The Editor on a Mini 6: the map of the pedal has two rows of three switches, 1, 2, 3 and A, B, C](images/mini6.png "A patch in the Editor of the app with a simulated Mini 6.")

## Install Bosun on a Mini 6

Follow the [first installation](install.md) and choose **MIDI Captain Mini 6 (6 switches)** under **Captain model**. Before it writes anything, the installer saves and checks the complete copy of the pedal, and it checks that the pedal has the memory Bosun needs: if not, it stops and nothing is written.

If the model could not be stored at the end, the installation still finishes, and the app asks **Which MIDI Captain is this?** when you first connect.

## Change the model

1. Open **Maintenance**, **Pedal model**.
2. Choose your model and press **Apply and restart**.

![The Pedal model part of Maintenance: MIDI Captain (10 switches) is chosen and marked current, MIDI Captain Mini 6 (6 switches) is the other choice](images/pedal-model.png "The Pedal model part of Maintenance in the app, with a simulated 10-switch pedal.")

The pedal restarts and the app connects again. Profiles, patches and settings are not touched. A wrong choice does no harm: the switches and lights are in the wrong places until you choose the right model.

The model belongs to the pedal, not to a profile. It stays through updates and changes of profile, and a [backup](backup.md) does not carry it to another pedal.

## Bring a configuration from a 10-switch Captain

Backups and profiles made on a 10-switch Captain can be imported on a Mini 6. What belongs to the switches that the Mini 6 does not have (4, UP, D, DOWN) is kept and never happens:

- The Editor lists those switches under **Not on this pedal**, each with a button to remove it.
- **Settings** lists what was set for the missing switches and jacks in the same way, each with **Remove**.
- Expression pedals stay off. A profile made on a Mini 6 has no settings for them at all.

On the 10-switch Captain, UP and DOWN often change bank. On a Mini 6, give two other switches that job with the [quick setup](quick-setup.md) recipe **Bank up / down**, or use a [long hold](banks.md#change-bank-with-your-feet).

## Six switches for a Kemper

For a Kemper profile, the [starter layout](starter-layout.md) offers a layout that fits six switches: A, B and C load rigs 1 to 3, 1 and 2 load rigs 4 and 5, and 3 changes bank, up with a press and down with a long hold. Change any of it in the window before you press **Create layout**.

## Help to try it

If you try Bosun on a Mini 6, please [tell the project](https://github.com/danmigdev/bosun-midi-captain/issues):

- whether the installer accepted the pedal, or the exact words it showed;
- whether each switch does what the switch of the same name does in the Editor;
- whether each switch's lights have the colour of that switch;
- whether the screen is the right way up.

::: tried
Nothing about the Mini 6 was tried on a real pedal. Its support is checked by automatic tests and with a simulated pedal only.
:::

## Where to go next

- [Install Bosun](install.md).
- [What was tried](tested.md).
