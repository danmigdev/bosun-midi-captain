# Stage configuration

Open **Stage** in Bosun Desktop or Android, or open the browser address described
in the [Raspberry Pi setup guide](../tools/rpi-hub/README.md).

![Stage rendered on the Raspberry Pi](ui-test-screenshots/stage_vnc.png)

Stage shows the playing rig, bank, expression mode and switch assignments.
Active effects and the selected rig have a stronger background colour. On an
interactive Stage page, tap or click a switch tile to operate its configured
action. The VNC viewer is read-only.

When the rig changes, the layout stays put: the new rig's name appears at once,
the switch tiles keep their previous labels, unlit and inactive, until the new
rig's assignments arrive (a fraction of a second), and effects light up as the
Kemper reports them.

Use **+ / -** to browse banks or tap **BANK** to open the bank grid. See
[bank selection](stage-bank-selection.md) to choose immediate loading or
preselection.

## Tuner

Activating the Kemper tuner opens a dedicated fullscreen display with a large
note, accidental and horizontal pitch indicator, with large ♭ and ♯ symbols
beside its axis. The display contains no text labels. Orange indicates a flat
or sharp note; green highlights the centre when the pitch is in tune. Missing
or invalid feedback hides the active needle. The scale
shows relative Kemper pitch deviation, not a calibrated cents measurement.

Switching the Kemper tuner off returns automatically to Stage. **X** or
Escape closes only the display and leaves the Kemper tuner on. To reopen it,
switch the Kemper tuner off and on again. Stage has no compact tuner readout
beside VOL/WAH. These display controls do not change rigs or mute settings.

The view adapts to the Pi's wide panel and to portrait/landscape phones. The
**Tuner** appearance settings control its note font, colour and size.

## Wah pedal indicator

On Kemper profiles the header shows what the wah pedal controls right now,
wherever the pedal is plugged in: a Captain expression jack set to Kemper wah,
or a Kemper pedal input set to Wah Pedal.

- **WAH**: a wah is on in the current rig, either the fixed Wah of the Player
  or PROFILER MK2, or a wah effect in any effect slot.
- **VOL**: no wah is on and the Kemper's **WahPedal > Volume** option is on, so
  the same pedal controls volume. This is the Player's default.
- **OFF**: no wah is on and **WahPedal > Volume** is off, for example when
  volume has its own pedal.
- **---**: not known yet, while a rig loads or the Kemper is disconnected.

The Kemper does not report **WahPedal > Volume** over MIDI. Match it with
**Wah pedal controls volume when no wah is on** in Bosun's Settings (on by
default). The indicator appears on every Kemper profile, including the Mini 6,
and the pedal screen shows the same text when its layout includes the **Wah
pedal** field.

## Appearance

The settings button beside VOL/WAH opens the appearance panel. Change fonts,
text sizes and colours for each section. Dropdown lists and the settings panel
scroll when needed. Text sizes default to **100%**, with a range of **10% to
500%**. Reset restores the default.

The **VOL / WAH** section controls the expression label's font, colour and size
(10%–500%). This indicator displays text only.

On Kemper profiles, **Morph bar** sets the font and size of the bar's BASE,
MORPH and position text, and **Morph controls** the font, colour and size of the
panel opened by **Controls**. BASE and MORPH keep their blue and red, the two
ends of the bar. See [Morph controls and display](morph.md).

**BANK**, **RIG** and **VOL / WAH** use the same base text size in both landscape
and portrait. Their separate appearance settings still allow different fonts
or size percentages.

**Rounded corners** has one **Corners** slider shared by the screen frame (also
used by the bank picker), the two outer corners of the bottom switch row, and
the top-right corner of the **X** buttons in Stage and its dialogs. It ranges from **0%** (square)
to **200%**, with **75%** as the default. Other button corners
keep their existing shape. Changes apply immediately and persist across reloads.
The group's **Reset** restores default rounding while preserving fonts and colours.

The outer frame has a small, softly pulsing highlight that travels clockwise
once every 24 seconds and follows the configured corners.

Preferences belong to the browser or app where they were saved. To configure
the HDMI kiosk's appearance, use its connected mouse or touch input. A separate
browser Stage page has its own settings; the VNC viewer cannot change them.

Close the appearance panel with **X**. In Desktop and Android, the main Stage
**X** returns to the editor; Android's Back action also exits Stage. In the
standalone browser and Pi kiosk, the main **X** reloads the Stage page.

## Bluetooth and Wi-Fi icons

With a Raspberry Pi, Stage shows the Pi's Bluetooth and Wi-Fi as small icons
beside the **X** and appearance buttons: on the Pi's HDMI display, in a browser
Stage page, and in Bosun Desktop or Android connected to the Pi over the network
or Bluetooth. They show status only; they are not buttons.

![Pi Stage on the 1920 x 440 bar with the Bluetooth icon, its pairing badge 4m, and the hotspot icon](ui-test-screenshots/stage-status-icons.png)

- **Bluetooth** (the Bluetooth rune): the Pi accepts the Android app over
  [Bluetooth](../tools/rpi-hub/README.md#connect-android-over-bluetooth). It
  turns green while an app is connected over Bluetooth. While the Pi accepts
  new pairings, a badge under it shows the minutes left, for example **4m**,
  until the pairing window closes.
- **Hotspot** (a mast sending to both sides): the Pi runs its own Wi-Fi network.
- **Wi-Fi** (the Wi-Fi fan): the Pi is connected to a home network.

Like Bluetooth, the hotspot or Wi-Fi icon turns green while a device uses
Bosun through the Pi's Wi-Fi: the app, or Stage in a phone's browser. Devices
on Ethernet and the Pi's own HDMI Stage do not count.

An icon appears only while its radio is on and working. It is hidden while
Bluetooth is not ready, while the Wi-Fi is off or not connected, on a Pi whose
Wi-Fi Bosun cannot manage (see [Wi-Fi from the app](../tools/rpi-hub/README.md#wi-fi-from-the-app)),
and over USB, where there is no Pi. With both hidden, the header is laid out
exactly as without them. Screen readers name each icon, for example
"Bluetooth on, pairing open 4 min", "Hotspot Bosun-RPi3" or "Wi-Fi HomeNet".

The Pi's Stage updates the icons as soon as something changes, including a
pairing window opened with the
[footswitch shortcut](../tools/rpi-hub/README.md#footswitch-shortcuts). The hub
also checks the Wi-Fi every 30 seconds, as it can change outside Bosun. Desktop
and Android ask the Pi every 5 seconds while Stage is open. Nothing moves: the
badge only counts down.

## Raspberry Pi display

The [Pi installer](../tools/rpi-hub/README.md#install-on-the-pi) configures Stage
to start automatically over HDMI. The Pi uses the connected panel's preferred
resolution, or a 1920 x 440 output when no panel is attached. The Pi kiosk keeps
light bars steady to reduce rendering work.

Use the [VNC instructions](../tools/rpi-hub/README.md#view-the-actual-pi-display-on-windows)
to observe that actual display remotely. The separate browser display preview
renders on the viewing computer and is intended for checking a 1920 x 440 layout.
