# Stage

Stage is the display for playing. It shows the rig that plays, its bank, and a tile for every switch of the Captain, in letters you can read from where you stand. It follows the Kemper and the Captain by itself, and on a touch screen or with a mouse you can play it too.

![Stage: the rig ACOUSTIC, BANK 1 and RIG 1, 120 BPM and VOL at the top, the Morph bar, the top row with COMP lit and EQ, CHORUS, DELAY and TUNER, the bottom row with the rigs ACOUSTIC, CLEAN, CRUNCH, HEAVY and LEAD](images/stage.png "Stage in a wide window, with a simulated pedal and a simulated Kemper.")

## Open Stage

- **In the app**, on a computer or on Android: press **Stage** in the navigation. The **X** at the top right goes back to the editor; on Android the Back button does too.
- **On a Raspberry Pi with a display:** Stage starts by itself at power-on ([Raspberry Pi](raspberry-pi.md)).
- **In a browser**, with a Raspberry Pi on your network: open the Pi's Stage address ([Raspberry Pi](raspberry-pi.md#stage-in-a-browser)).

## Read it

- **The rig's name**, large at the left, as the Kemper reports it.
- **+** and **−**: the next bank and the bank before. **BANK** opens the bank grid ([changing bank](stage-banks.md)).
- **RIG**: the rig's number.
- **BPM**: the tempo.
- **VOL**, **WAH** or **OFF**: what the wah pedal controls now (below).
- **The Morph bar**, under the top line, on a Kemper profile ([Morph](stage-morph.md)).
- **The tiles:** one for each switch, in the two rows of the Captain, with the switch's name in the corner and its label in the middle. An effect that is on, and the rig that plays, have a stronger colour.

## Play it

Tap or click a tile: it does what its switch does. An effect goes on or off; a rig tile loads its rig.

![Four steps on Stage: ACOUSTIC with COMP on, CHORUS switched on with a tap, the rig CLEAN loaded with a tap on its tile, and bank 2 with the rig BLUES after a tap on plus](images/stage-steps.gif "Stage in four pictures, in the app with a simulated pedal and a simulated Kemper: at rest, an effect on, another rig, the next bank.")

When the rig changes, Stage stays in place: the new name is there at once, the tiles keep their labels unlit for a fraction of a second until the new rig's switches arrive, and the effects light up as the Kemper reports them.

Turning on the Kemper's tuner opens the [tuner](stage-tuner.md) over the whole screen.

## The wah pedal indicator

On a Kemper profile the top line shows what the wah pedal controls right now, wherever the pedal is plugged in:

| It says | It means |
| --- | --- |
| **WAH** | A wah is on in this rig. |
| **VOL** | No wah is on, and the pedal controls the volume. This is how a Player starts. |
| **OFF** | No wah is on, and the pedal does not control the volume, for example because the volume has a pedal of its own. |
| **---** | Not known yet: a rig is loading, or the Kemper is not connected. |

Whether the pedal controls the volume when no wah is on is an option of the Kemper that Bosun cannot read. Tell Bosun in Settings ([expression pedals](expression-pedals.md#wah-or-volume-what-stage-shows)).

## On other screens

Stage fits itself to the screen. The pictures of this guide show it in the wide shape of the display that sits on a pedalboard, where whole names fit at the usual text size. On a tablet or a phone the same text is larger than its tile, and a long name moves sideways to show itself. Make the text smaller in [appearance](stage-appearance.md) if you want names to stand still.

![Stage on a tablet across: the same rig and tiles in two tall rows](images/stage-tablet.png "Stage in the shape of a tablet, with a simulated pedal. The text of the rig name, the bank and the switch labels is set to 55% in Stage appearance, so that whole names show in a still picture.")

![Stage on a phone upright: the rig name on top, then bank, rig, tempo and the wah indicator, then two rows of five narrow tiles](images/stage-phone.png "Stage in the shape of a phone held upright, with a simulated pedal. The text is set to between 45% and 60% in Stage appearance, so that whole names show in a still picture.")

## Where to go next

- [Changing bank](stage-banks.md).
- [Tuner](stage-tuner.md) and [Morph](stage-morph.md).
- [Appearance](stage-appearance.md): fonts, sizes and colours.
