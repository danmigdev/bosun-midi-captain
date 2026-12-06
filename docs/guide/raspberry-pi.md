# Raspberry Pi

A Raspberry Pi can sit between the Captain and the Kemper for good. It passes the MIDI by itself, shows Stage on a display, and lets the app reach the Captain from a computer or a phone without a cable. Once it is set up, the Pi is all that has to be on while you play.

![Stage on a Raspberry Pi display: the rig ACOUSTIC with its tiles, and beside the buttons at the top right a Bluetooth icon with the badge 4m and a hotspot icon](images/stage-pi.png "Stage as with a Raspberry Pi, with a simulated pedal and a simulated Pi: the Pi's Bluetooth and hotspot icons are at the top right.")

## What you need

- A **Raspberry Pi 3** with its power supply.
- A **microSD card** of 16 GB or more, a card reader, and a computer.
- A network with Internet for the Pi during the installation. A cable to the router is the simplest.
- For a display: an **HDMI screen** with its own power supply. For touch, its USB cable to the Pi as well.

## Set it up

The app's **Setup guide** takes you through this, with the exact words to type: choose a Raspberry Pi setup and open the step **Prepare the host**.

1. **Write the card.** With Raspberry Pi Imager, choose Raspberry Pi 3 and Raspberry Pi OS Lite (64-bit), and your card. In its settings, give the Pi the name `bosun`, your own user name and password, your Wi-Fi if you use it, and turn on SSH. Writing erases the card: check that it is the right one.
2. **Start the Pi.** Put the card in, connect the network and the power, and let the first start finish.
3. **Install Bosun on it.** In the Setup guide press **Save Raspberry Pi package**, type the user name you chose and the Pi's name, and the guide gives you one command. Paste it into PowerShell on your computer and type your password when it asks. Wait for **Bosun ready**.
4. **Connect.** Plug the Captain and the Kemper into two USB ports of the Pi. With a display, connect HDMI and the display's own power.
5. **Reach it from the app.** Choose **Raspberry Pi (network)**, **Find Raspberry Pi**, **Connect** ([ways to connect](connections.md#through-a-raspberry-pi-on-the-network)).

The package brings Stage with it; nothing else has to be installed on the Pi by hand. It does not install Bosun on the Captain: do that [from a computer](install.md) first.

If the installation fails, keep the message and check the Pi's Internet, the user name, the password and the name or address. The same command can be run again.

::: tried
A Raspberry Pi 3 was used for the tests of the releases. Installing on a freshly written card, and the Setup guide's command on macOS and Linux, were not tried. See [what was tried](tested.md).
:::

## Stage on the Pi's display

With an HDMI screen, Stage starts by itself when the Pi starts, and fits itself to the screen. On a touch screen, or with a mouse on the Pi, you can tap its tiles and set its [appearance](stage-appearance.md). On the Pi's display the **X** of Stage loads Stage again; there is no editor behind it.

## Stage in a browser {#stage-in-a-browser}

On any device on the Pi's network, type the Pi's name and `:8080` into a browser, for example `bosun.local:8080`. If the Pi has another name, or the name does not work, use its address instead. Stage in a browser can be tapped like any other, and keeps its own appearance.

## Edit through the Pi

Connected through the Pi, the app does all it does over USB: patches, settings, Stage. Close the app when you are done: the Captain goes on controlling the Kemper through the Pi.

[Updating](updating.md) the Pi and the Captain needs Bosun Desktop, on the Pi's network. Android can edit through the Pi, over the network or over [Bluetooth](pi-wireless.md), but it cannot update.

## Check it

Press a switch of the Captain that loads a rig: the Kemper changes rig, and Stage follows. Then close the app and try again: the Pi must do it alone.

## Where to go next

- [Bluetooth and Wi-Fi with a Pi](pi-wireless.md): a phone without your router, and the Pi's own hotspot.
- [Bosun Stand](stand.md), to carry the display on the Captain.
- [Updating](updating.md).
