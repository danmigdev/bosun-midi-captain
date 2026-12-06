# Expression pedals

The 10-switch Captain has two jacks for expression pedals. Each can be a wah, a volume, the Kemper's Morph, or any continuous control. The [Mini 6](mini6.md) has no such jacks: these settings are not shown there.

## Set up a pedal

1. Plug the pedal into the Captain and open **Settings**, **Expression pedals**.
2. Tick **enabled** for its jack, **EXP 1** or **EXP 2**.
3. Calibrate it: put the pedal at heel and press **Capture min**, then at toe and press **Capture max**. The bar shows where the pedal is.
4. Under **Sends**, choose what it controls: on a Kemper profile **Wah Pedal**, **Volume Pedal** or **Set Morph Position**, or a **Control Change** with its number for anything else.
5. Press **Save settings**, then move the pedal once: a jack sends nothing until its pedal has moved.

![The Expression pedals part of Settings: EXP 1 is enabled and active, with its bar, the calibration buttons and Kemper Player Wah Pedal chosen; EXP 2 is off](images/settings-expression.png "The Expression pedals part of Settings in the app, with a simulated pedal and a simulated position on EXP 1.")

- **invert** turns the pedal round: toe is the low end.
- **curve** changes how the travel is spread.
- **active** beside a jack means that its pedal has moved and is sending.

## Morph from a pedal

Choose **Set Morph Position** under **Sends**. Heel is the Base sound and toe is the Morph sound. Stage shows the last position that Bosun sent on its [Morph bar](stage-morph.md).

## Wah or volume: what Stage shows

On a Kemper profile, Stage shows what the wah pedal controls right now: **WAH**, **VOL** or **OFF** ([Stage](stage.md#the-wah-pedal-indicator)). The Kemper does not tell Bosun whether its option **WahPedal > Volume** is on, so tell Bosun yourself: in **Settings**, at the bottom, tick or untick **Wah pedal controls volume when no wah is on**. It is ticked at first, as on a Player.

![The Kemper Player target part of Settings, with the box Wah pedal controls volume when no wah is on ticked](images/settings-kemper.png "The Kemper Player target part of Settings in the app, with a simulated pedal.")

## For one patch only

A patch can send something else from a pedal than the profile does: open the patch in the **Editor** and use **Expression** ([footswitches](footswitches.md#for-one-patch-only-the-expression-pedals)).

## Where to go next

- [Morph](stage-morph.md).
- [Stage](stage.md).
