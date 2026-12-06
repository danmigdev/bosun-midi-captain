# The Captain's screen and lights

The Captain has a small screen of its own and a light on every switch. This page sets what the screen shows while you play, your logo at power-on, the screensaver, and how bright everything is.

## What the screen shows

The **Screen layout** page is a small editor for the Captain's screen. Each line of the list is one piece of text on the screen; the preview at the right shows the result with sample values.

![The Screen layout page: four entries for the patch name, the bank, the rig and the wah pedal, each with its place, size and colour, and a preview of the pedal's screen with Heavy, BANK 1, RIG 23 and VOL](images/screen-layout.png "The Screen layout page of the app, with a simulated pedal: the layout that a Kemper profile starts with.")

1. Press **+ Add label** for a new piece of text.
2. Under **Field**, choose what it shows: the patch name, the bank, or one of the values of your device, such as the rig's name from the Kemper, the tempo, the tuner's note, the wah pedal or the Morph position.
3. **Prefix** and **Suffix** are words before and after the value, such as `BANK`.
4. Place it with **H-align**, **V-align** and the two offsets, and choose its **Size** and **Color**. **Scroll** lets a long text move sideways.
5. Press **Save**.

- **↑ Top**, **⇅ Even** and **↓ Bottom** arrange all entries at once.
- **Reset to plugin default** brings back the layout that the profile's device starts with.
- **+ Add pedal indicator** adds, at the bottom right, what the wah pedal controls right now: WAH, VOL or OFF.
- The red **×** of an entry removes it.

## Brightness, rotation and the logo's time

In **Settings**, **Display**:

- **Brightness (0–100)** of the screen.
- **Rotation**, for a Captain that sits the other way round.
- **Startup logo (seconds)**: how long the logo stays at power-on, from 0 to 60. With 0 there is none; a press on a switch ends it early.

![The Display part of Settings: brightness 80, rotation 180 degrees, startup logo 2 seconds, screensaver after 0 minutes, the screensaver effect Mix and the button Show now](images/settings-display.png "The Display part of Settings in the app, with a simulated pedal.")

Most settings work as soon as you save them. Changes to the display need a restart of the pedal; the screensaver below does not.

## Your own logo at power-on

1. Open **Settings**, **Startup logo**.
2. Press **Choose image…** and pick a PNG, JPEG, SVG or WebP picture. It is made to fit. A simple logo on a dark or see-through background works best.
3. **Use Bosun logo** brings the anchor back.

![The Startup logo part of Settings: the Bosun anchor as it is shown on the pedal, and the buttons Choose image and Use Bosun logo](images/settings-logo.png "The Startup logo part of Settings in the app, with a simulated pedal.")

With a Raspberry Pi, the same logo is also on the Pi's startup screens, above its version line and progress bar.

## The screensaver

In **Settings**, **Display**:

1. Set **Screensaver after (minutes)**. With 0 it is off, as at first.
2. Choose the **Screensaver effect**: Bounce, Breathe, Drift, or Mix, which goes through the three.
3. Press **Save settings**. **Show now** shows the effect on the pedal straight away, also when the screensaver is off.

The screensaver shows your startup logo, on the Captain's screen and on a Raspberry Pi's Stage display.

- The first press on a switch only wakes the screens: it does not change the patch or an effect. A tap on Stage only wakes them too.
- A change of rig or patch, the Kemper's tuner going on or off, and changes from the app wake them as well. Moving an expression pedal does not.

## The lights of the switches

In **Settings**, **LEDs**:

- **Brightness (0–255)**: how bright a light is when its switch is on.
- **Off (dimmed) LED brightness (0–255)**: how bright the light of a latched switch stays when it is off. A lower number makes on and off easier to tell apart.

![The LEDs part of Settings: brightness 64, and the dimmed brightness 4](images/settings-leds.png "The LEDs part of Settings in the app, with a simulated pedal.")

The colour of each light is set with its switch ([footswitches](footswitches.md)).

## Where to go next

- [Stage](stage.md), the big display.
- [Expression pedals](expression-pedals.md).
