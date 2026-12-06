# Android

Bosun on Android is the same app as on a computer. A phone or tablet can edit the Captain, show Stage, and pass the MIDI between the Captain and a Kemper. One thing it cannot do: install or update Bosun on the Captain or on a Raspberry Pi. That needs Bosun Desktop.

![The app on a phone: the top bar with the menu, Connected and Bridge ON, and Home with the connection, the active profile Live and the current patch ACOUSTIC](images/android-home.png "The app on a phone, with a simulated pedal.")

## Install it

You need Android 10 or later. Download `bosun.apk` from the project's [releases page](https://github.com/danmigdev/bosun-midi-captain/releases) and install it. Use the release that matches the Bosun on your Captain.

## Three ways to the Captain

| Way | What you need | What the phone does |
| --- | --- | --- |
| **USB** | A phone with USB host (OTG) and an OTG adapter; with a Kemper on USB also a hub. | Edits, shows Stage, and passes the MIDI. |
| **Raspberry Pi (network)** | The phone on the Pi's network or on the Pi's hotspot. | Edits and shows Stage. The Pi passes the MIDI. |
| **Raspberry Pi (Bluetooth)** | The phone paired with the Pi. | Edits and shows Stage. The Pi passes the MIDI. |

The connection screen and its choices are in [ways to connect](connections.md); pairing and the hotspot are in [Bluetooth and Wi-Fi with a Pi](pi-wireless.md).

## The phone as the hub

With no computer and no Pi on stage, the phone sits between the Captain and the Kemper.

1. Connect a USB hub to the phone with an OTG adapter, and the Captain and the Kemper to the hub.
2. Open Bosun, choose **USB**, and allow the USB access that Android asks for.
3. Check that the top bar says **Bridge ON**. If it says **Bridge OFF**, tap it.
4. Open **Stage**, and leave Bosun open while you play.

Use a hub with its own power if the phone cannot feed the Captain. Whether the phone can charge at the same time depends on the phone and the hub. The Kemper uses its own power supply.

To only set up the Captain you need neither a Kemper nor a hub: the Captain alone on the phone's OTG adapter is enough.

## Find your way on a small screen

The navigation is behind the three lines at the top left. The pages are the same as on a computer.

![The menu of the app on a phone: Home, Stage, Patches, Editor, Setlist, Screen layout, Settings, Maintenance, MIDI Monitor and Log](images/android-menu.png "The menu of the app on a phone, with a simulated pedal.")

In **Stage**, Android's Back button goes back to the editor. Turn the phone on its side for wider tiles, and make the text smaller in [appearance](stage-appearance.md) if names do not fit.

## Where to go next

- [Stage](stage.md).
- [Bluetooth and Wi-Fi with a Pi](pi-wireless.md).
