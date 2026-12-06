# Morph

Morph is the Kemper's way from one sound of a rig to another: the Base sound and the Morph sound. Bosun moves between them from Stage, from a footswitch or from an expression pedal. You make the two sounds, their rise and fall times and the button's behaviour on the Kemper or in Rig Manager; Bosun does not change them.

## The Morph bar on Stage

On a Kemper profile, a bar from **BASE** to **MORPH** is under Stage's top line. Press **Controls** at its right end for the controls; they stay open when the rig changes.

| Control | What it does |
| --- | --- |
| **Base** | Goes to the Base sound: position 0%. |
| **Morph** | Goes to the Morph sound: position 100%. |
| **Position** | Any position from 0 to 100%. It is sent when you let go of the slider. |
| **Trigger Morph** | One press of the Kemper's Morph button, with the timing that the rig has. |

![Four steps: the Morph bar says Unknown, the controls are opened, Morph sets the bar to 100 percent, and a position of 65 percent](images/stage-morph-steps.gif "The Morph bar in four pictures, in the app with a simulated pedal and a simulated Kemper: unknown, the controls, Morph, a position of 65%.")

The position controls work like an expression pedal: they go straight to the position, without the rise and fall times of the button. For a Morph that lasts while you hold, use a footswitch.

## What the bar says

![The Morph bar with its controls open: BASE at the left, a marker at about two thirds, MORPH and Set 65% at the right, and the buttons Base, Position, Morph and Trigger Morph](images/stage-morph.png "The Morph bar of Stage with its controls, with a simulated pedal and a simulated Kemper.")

- **Set 65%** means that Bosun last sent that position. It is not a measurement: the Kemper does not report where its Morph is, nor whether the rig has anything to morph.
- **Unknown** means that Bosun cannot say. It says so after a change of rig or profile, after a press of the Morph button, when the Kemper is not connected, and when something else moved the Morph.

::: note
The bar never moves by itself to imitate a rise or a fall. What it shows is the last thing Bosun asked for.
:::

While a new rig loads, for about half a second, the controls are off.

## A footswitch for Morph

1. Open a patch of a Kemper profile in the **Editor**.
2. Click a switch that says `unbound`, and press **+ Morph Button**.
3. Press **Save**.

The switch now presses the Kemper's Morph button when you step on it and lets it go when you lift your foot. Whether that changes over for good or only while you hold is decided by the rig on the Kemper. The switch's light shows the press, not the sound that plays.

To go to a fixed position from a switch instead, add **Set Morph Position** to one of its actions and type the **Position (%)** ([footswitches](footswitches.md)).

## An expression pedal for Morph

In **Settings**, **Expression pedals**, choose **Set Morph Position** under **Sends** for the pedal's jack: heel is Base, toe is Morph ([expression pedals](expression-pedals.md)). The bar on Stage follows the positions that the Captain sends. The [Mini 6](mini6.md) has no jacks for pedals: use footswitches there.

## On the Captain's screen

In **Screen layout**, add the field **Morph last commanded position**. The Captain's screen then shows `SET 65%`, or `?` when the position is unknown ([the Captain's screen and lights](captain-screen.md)).

::: tried
Automatic checks cover what Bosun sends for Morph and how Stage shows it, with a simulated device. Morph with a real Kemper, from end to end, was not tried yet.
:::

## Where to go next

- [Appearance](stage-appearance.md): the text of the bar and of its controls.
- [Expression pedals](expression-pedals.md).
