# What was tried

Bosun is tested by automatic checks and, for some things, on real hardware. This page says which is which, in the words of the project's own records. A thing that is not listed as tried on hardware was not.

## At a glance

| | State |
| --- | --- |
| MIDI Captain, 10 switches | Supported. Bosun needs the model with 8 MiB of memory; the installer checks it and stops without writing if the pedal is another one. |
| MIDI Captain Mini 6 | Experimental. Not tried on a real pedal. |
| Kemper Player | Tried on hardware. |
| Kemper Head, Rack, Stage | Experimental. The test on hardware is pending. |
| Generic MIDI | A profile for any other device. |
| Bosun Desktop on Windows | The first installation was tried on Windows. |
| Bosun Desktop on macOS and Linux | Not tried. |
| Bosun on Android | Tried with a Pixel 8 Pro for release 0.8.8. |
| Raspberry Pi | A Raspberry Pi 3 was used for the tests. |

## The first installation

::: tried Windows, from PaintAudio firmware 5.15
On 19 September 2026, a development build of the Bosun Desktop installer, run through the Setup guide, installed Bosun on a 10-switch Captain straight from the official PaintAudio firmware 5.15, on Windows. The installer saved and checked its own complete copy first; the profile, the settings and the six patches that the pedal had before were put back afterwards and compared; and the Captain controlled the Kemper and Stage again in its Raspberry Pi setup.

The trial was not repeated with the programs of the release. It does not show that other factory firmware versions or other Captain models work. Running on macOS and Linux, installing on a freshly written Raspberry Pi card, and recovery after an interrupted write were not tried.
:::

## Kemper

::: tried Player, release 0.8.2
A 10-switch Captain and a Kemper Player, both by USB on a Raspberry Pi. With the Kemper Player profile, every rig change in bank 1 was confirmed by the rig name that the Kemper reported, in about one second, and effect switches were confirmed by the Kemper in under 0.2 seconds. The first rig name and the effect states arrived on connection. The switches were set off through Bosun, not pressed by foot.

A PROFILER profile was also run against the same Player. That tries what the two profiles share; it is not a test of a PROFILER. No Head, Rack or Stage was connected.
:::

Morph with a real Kemper, from end to end, was not tried yet ([Morph](stage-morph.md)).

## Release 0.9.0

::: tried With a simulated pedal, and with the firmware built for a computer
Release 0.9.0 brings the [starter layout](starter-layout.md) and the new patch that loads its own rig. Both are in the app; the Captain's firmware and the Raspberry Pi's programs changed only their version number.

Tried:

- the starter layout and a new patch in the app with a simulated pedal;
- what the app writes for a starter layout, given to Bosun's firmware built to run on a computer, for a Kemper Player profile and for a PROFILER profile in Performance mode: the rig switches, an effect switch and the bank switch sent the MIDI they should.

Not tried on hardware:

- the starter layout and the new patch with a real Captain and a real Kemper;
- the first profile made active from the welcome;
- the Mini 6.

Those are covered by automatic tests.
:::

## Release 0.8.8

::: tried Raspberry Pi 3, 10-switch Captain, Kemper Player, Pixel 8 Pro
Tried:

- the Pi and the Captain updated from Bosun Desktop, and the Captain's firmware installed again over USB;
- pairing the phone and editing over Bluetooth;
- the Wi-Fi shortcut turning the hotspot off and on, also with a second press while the change was running;
- the icons of Stage on the Pi's display, with the phone on the hotspot.

Not tried on hardware:

- the Bluetooth pairing shortcut;
- the `Wi-Fi switching...` notice;
- Wi-Fi changes from the app, such as renaming the hotspot or joining a home network;
- the Mini 6;
- Bluetooth on Android 10 and 11.

Those are covered by automatic tests.
:::

## Bosun Stand

The [stand](stand.md) was checked in CAD. Whether the printed parts fit and how much they carry was not tried yet.

## The pictures of this guide

Every screenshot and animation was made with the app itself and a **simulated pedal**: a stand-in that answers the app as a Captain with Bosun would, with made-up rigs. Where a picture shows a Raspberry Pi, a Kemper, an installation or an update, those are simulated too. The pictures show what the screens look like. They are not a test of anything.

## Where to go next

- [MIDI Captain Mini 6](mini6.md) and [Kemper Head, Rack and Stage](kemper-profiler.md).
- The project's [release notes](https://github.com/danmigdev/bosun-midi-captain/releases), for what each release tried.
