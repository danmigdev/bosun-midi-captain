# Choose your setup

The Captain has one USB port, and it connects to one device at a time. What you plug it into decides who passes the notes between the Captain and the Kemper, and where you see Stage. Choose one of the six setups before you connect anything.

## The six setups

| Setup | What passes MIDI | Where Stage is | What must stay on while you play |
| --- | --- | --- | --- |
| Captain straight to the Player | The Player | Nowhere: the Captain's own screen only | Captain and Player |
| Captain + Android + Kemper | Bosun on Android | Phone or tablet | Android, with Bosun open |
| Captain + computer + Kemper | Bosun Desktop | Computer | The computer, with Bosun open |
| Captain + Raspberry Pi + Kemper | The Raspberry Pi | If you want, in the app or a browser on your network | The Pi |
| Raspberry Pi + HDMI display | The Raspberry Pi | An HDMI screen, by itself at power-on | The Pi and the display |
| Raspberry Pi + Android without a cable | The Raspberry Pi | Phone or tablet, over Wi-Fi or Bluetooth | The Pi; the phone can go |

A USB hub alone passes no MIDI: it only adds ports. Android, a computer or a Raspberry Pi has to run Bosun between the Captain and the Kemper.

## The Setup guide in the app

The same choice is in the app. Press **Setup guide** in the top bar, choose your **Kemper model** and the result you want: the guide shows the cables, what you need, and the steps for that setup.

![The Setup guide: a list for the Kemper model and six setups to choose from, such as Captain + Kemper Player and Raspberry Pi 3 + HDMI display](images/setup-guide.png "The first step of the Setup guide in the app, with a simulated pedal.")

The guide has five steps: **Choose your setup**, **Prepare the Captain**, **Prepare the host**, **Connect your devices**, **Test and FAQ**.

![The five steps of the Setup guide for Raspberry Pi 3 + HDMI display: the choice, the Captain, the host, the connections with their diagram, and the final check with questions and answers](images/setup-guide-steps.gif "The five steps of the Setup guide in five pictures, in the app with a simulated pedal: choose, prepare the Captain, prepare the host, connect, test.")

Each release also has the Setup guide as one file, `Bosun-<version>-setup-guide.html`, on the project's [releases page](https://github.com/danmigdev/bosun-midi-captain/releases). It opens in a browser without a network.

## Captain straight to the Player

![Diagram: the MIDI Captain's USB-B port to the Kemper Player's USB host port with one USB data cable; the Captain's display only](images/setup-direct.png "The Setup guide's diagram for Captain + Kemper Player, from the app with a simulated pedal.")

1. On your computer, make and save your profile on the Captain first.
2. Move the Captain's USB cable to the Player.
3. To edit later, connect the Captain to the computer again.

There is no Stage in this setup. A phone on the Player's other USB port does not reach the Captain.

## Android as the hub

![Diagram: the MIDI Captain and the Kemper Player both go by USB to a hub on an Android device with an OTG adapter, which passes MIDI and shows Stage](images/setup-android.png "The Setup guide's diagram for Captain + Android + Kemper, from the app with a simulated pedal.")

You need Android 10 or later with USB host (OTG), a USB hub and an OTG adapter. Use a powered hub if the phone cannot feed the Captain. See [Android](android.md).

## A computer as the hub

![Diagram: the MIDI Captain and the Kemper Player both go by USB to a computer, which passes MIDI and shows Stage](images/setup-desktop.png "The Setup guide's diagram for Captain + computer + Kemper, from the app with a simulated pedal.")

Connect the Captain and the Kemper to two USB ports of the computer, or to a hub on it. Bosun Desktop passes MIDI and shows Stage; leave it open while you play.

## A Raspberry Pi as the hub

![Diagram: the MIDI Captain and the Kemper Player go by USB to a Raspberry Pi 3, which passes MIDI; the app or a browser reaches it over the network](images/setup-pi.png "The Setup guide's diagram for Captain + Raspberry Pi 3 + Kemper, from the app with a simulated pedal.")

The Pi passes MIDI by itself. The app is only needed to edit, from a computer or a phone on the same network. See [Raspberry Pi](raspberry-pi.md).

### With an HDMI display

![Diagram: as before, and the Raspberry Pi sends video over HDMI to a Stage display that has its own power supply and, if you want, a USB touch cable to the Pi](images/setup-pi-display.png "The Setup guide's diagram for Raspberry Pi 3 + HDMI display, from the app with a simulated pedal.")

Stage starts by itself on the screen. HDMI carries the picture, not the power: the display needs its own supply. A touch screen also needs its USB cable to the Pi; without it the screen only shows Stage.

### With Android and no cable

![Diagram: as before, and an Android device reaches the Raspberry Pi over Wi-Fi for the editor and Stage](images/setup-pi-wireless.png "The Setup guide's diagram for Raspberry Pi + Android over Wi-Fi, from the app with a simulated pedal.")

The phone reaches the Pi over your Wi-Fi, over the Pi's own hotspot, or over Bluetooth. See [Bluetooth and Wi-Fi with a Pi](pi-wireless.md).

## Head, Rack or Kemper Stage with two MIDI cables

Head, Rack and Stage can use USB as above, or two MIDI cables. Choose your model and **Two MIDI DIN cables** in the Setup guide.

![Diagram: the MIDI Captain and a Kemper Stage joined by two DIN cables, MIDI IN and OUT; the Captain goes by USB to a Raspberry Pi with an HDMI Stage display](images/setup-din.png "The Setup guide's diagram for a Kemper Stage over two MIDI DIN cables with a Raspberry Pi and a display, from the app with a simulated pedal.")

- Captain **MIDI OUT** to Kemper **MIDI IN**, and Kemper **MIDI OUT** (not THRU) to Captain **MIDI IN**. The second cable brings back rig names and effect states.
- Use the same MIDI channel on both.
- Leave the Kemper's USB cable out in this setup.
- Power the Captain by its own supply, or from the device on its USB port.

Support for Head, Rack and Stage is experimental: see [Kemper Head, Rack and Stage](kemper-profiler.md).

## Where to go next

- [Install Bosun](install.md) on your computer and on the Captain.
- [Ways to connect](connections.md), for the connection screen of the app.
