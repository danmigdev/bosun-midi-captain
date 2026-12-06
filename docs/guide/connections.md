# Ways to connect

The app reaches the Captain in three ways: by a USB cable, through a Raspberry Pi on your network, and from Android through a Raspberry Pi over Bluetooth. This page is about the app's connection screen and about the MIDI bridge.

## One device at a time

The Captain's USB port goes to one device: the Kemper, a phone, a computer or a Raspberry Pi. A splitter cannot share it. When the Captain is on a Raspberry Pi, the app reaches it through the Pi, not with a second cable.

## Over USB

1. Connect the Captain to the computer, or to an Android device with an OTG adapter.
2. In the app, leave **USB** chosen and press **Connect**. On Android, allow the USB access that the phone asks for.

With the Captain plugged in, Bosun Desktop usually connects by itself.

![The Connect your pedal screen with USB chosen, the Connect button, Advanced, and the link Install firmware for a new pedal](images/connect.png "The connection screen of the app, with no pedal connected (simulated).")

You do not need a Kemper or a hub to set up the Captain: the Captain alone on the computer or the phone is enough.

Under **Advanced**, **manual port pick** lets you choose the port yourself. Use it only when **Connect** finds the wrong device.

## Through a Raspberry Pi on the network

1. Have the computer or phone on the same network as the Pi.
2. Choose **Raspberry Pi (network)** and press **Find Raspberry Pi**.
3. Click the Pi that was found, and press **Connect**.

![The connection screen with Raspberry Pi (network) chosen: the address bosun.local, the port 9876, Find Raspberry Pi, one Raspberry Pi found and selected, and Connect](images/connect-network.png "The connection screen of the app after a Raspberry Pi was found (a simulated one).")

If the Pi is not found, type its name or address under **IP address or hostname** and `9876` under **Port**. On the Pi's own hotspot the address is `10.42.0.1`, unless you changed it. The app remembers the Pi and goes back to it the next time.

See [Raspberry Pi](raspberry-pi.md).

## From Android over Bluetooth

Without any network, Android reaches a Raspberry Pi over Bluetooth: choose **Raspberry Pi (Bluetooth)**. See [Bluetooth and Wi-Fi with a Pi](pi-wireless.md).

## The MIDI bridge

When the Captain and a Kemper are both on USB at a computer or an Android device, something has to pass the MIDI between them. That is the bridge of the app.

![The top bar of the app with the green button Bridge ON](images/topbar.png "The top bar of the app with the bridge on, with a simulated pedal and simulated MIDI ports.")

- **Bridge ON** in the top bar: the app is passing MIDI. The app tries to start the bridge by itself when it connects.
- **Bridge OFF**: it is not. Press the button to start it.
- **Leave the app open while you play.** The bridge stops with it.

You need no bridge in three cases: the Captain straight on the Player, a Raspberry Pi (it passes MIDI by itself), and two MIDI cables to a Head, Rack or Stage.

## Disconnect

**Disconnect**, at the bottom of the navigation, lets go of the pedal. Save your changes first.

## Where to go next

- [Choose your setup](choose-your-setup.md), for the cables.
- [Troubleshooting](troubleshooting.md), if the Captain or the Pi is not found.
