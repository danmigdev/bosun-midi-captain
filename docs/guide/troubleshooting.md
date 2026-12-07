# Troubleshooting

Find what you see, read why, and do what it says. If nothing here fits, [ask the project](https://github.com/danmigdev/bosun-midi-captain/issues).

## Connecting

### The Captain is not found

**Why:** the cable carries no data, another program holds the Captain, or it is not connected straight to the computer.

**Do:**

- Use a USB cable that carries data, and connect the Captain straight to the computer for an installation.
- Close other programs that talk to the Captain.
- Unplug other boards of the same kind while you install.
- In the installer, if the Captain does not restart for the installation by itself, follow the instructions of your current firmware. PaintAudio firmware 5 comes with a page, `MIDICAPTAINBOOT.HTML`: open it in Chrome or Edge, choose **BOOT** and select the Captain. The installer goes on by itself.
- On a Captain with its factory firmware, holding switch 1 at power-on opens the factory's own USB setup. That is not what the installer needs.
- On a Captain that has Bosun, **Maintenance**, **Enter bootloader** does it, or holding switch 1 (top left) alone for three seconds while you plug the Captain in.

### The Raspberry Pi is not found

**Why:** the app and the Pi are not on the same network, or the Pi cannot be found by name there.

**Do:**

- Put the computer or phone on the Pi's network and press **Find Raspberry Pi** again.
- Type the Pi's name or address under **IP address or hostname**, and `9876` under **Port**.
- On the Pi's own hotspot, join that Wi-Fi and use `10.42.0.1`. Stay on it even if the phone says it has no Internet.
- From Android without any network, use [Bluetooth](pi-wireless.md).

### The Pi is not in the phone's Bluetooth list

**Why:** the five minutes in which the Pi takes new phones are over.

**Do:** hold the **Bluetooth pairing** [shortcut](pi-wireless.md#two-shortcuts-on-the-captain) on the Captain, or restart the Pi, and pair within five minutes.

### Pairing fails after the phone forgot the Pi

**Why:** the Pi still knows the phone and refuses to pair with it a second time.

**Do:** the phone has to be removed on the Pi as well. The project's [Raspberry Pi document](https://github.com/danmigdev/bosun-midi-captain/blob/main/tools/rpi-hub/README.md#connect-android-over-bluetooth) has the commands.

### The Pi cannot be reached after a Wi-Fi change

**Do:** connect with a network cable, or from Android over Bluetooth, and choose another setting under **Raspberry Pi Wi-Fi**. Or turn the Wi-Fi off and on with the **Wi-Fi on/off** shortcut: it comes back as it was.

## Playing

### Stage opens, but it does not follow the Kemper

**Why:** seeing Stage only shows that the app reaches the Captain. The MIDI between the Captain and the Kemper is another matter.

**Do:**

- Check the cables against the diagram of [your setup](choose-your-setup.md).
- Check that the profile is the one for your Kemper, and that the MIDI **Channel** in Settings is the Kemper's.
- With the Captain and the Kemper on USB at a computer or phone: the top bar must say **Bridge ON** ([ways to connect](connections.md#the-midi-bridge)).
- With two MIDI cables: check both, and leave the Kemper's USB cable out.

### A rig switch does nothing in some patches

**Why:** a switch of the **Preset navigation row** loads its rig only in a patch that leaves that switch `unbound`. A patch can have the switch bound to an action that sends nothing, as patches made by earlier versions of the app have.

**Do:** open the patch in the **Editor**, open the switch and press **Unbind switch**. To do it in all patches of a Kemper profile at once, run the [starter layout](starter-layout.md) with **Give the existing patches these switches too** ticked: it replaces what their switches do.

### Stepping on a patch does not load its rig

**Why:** the patch sends nothing when it becomes current: its **On enter** is empty.

**Do:** open the patch in the **Editor** and add the rig to **On enter**, for example **Kemper Player · Select Rig** with the bank and the rig ([footswitches](footswitches.md)). The [starter layout](starter-layout.md) with the box for existing patches ticked does it for every patch that sends nothing on enter.

### The top bar says Bridge OFF

**Why:** the bridge between the Captain and the Kemper is not running.

**Do:** check that both are connected by USB and switched on, then press **Bridge OFF** to start it.

### A banner says "Plugin features unavailable - core MIDI only"

**Why:** the app could not read from the pedal what your device can do. The editor still works, with plain MIDI messages only.

**Do:** press **Retry** on the banner.

### The Morph bar says Unknown

That is not a fault. Bosun shows the last position it sent, and says **Unknown** when it cannot know: after a rig change, after a press of the Morph button, or when something else moved the Morph. See [Morph](stage-morph.md#what-the-bar-says).

### Names on Stage are cut off or move sideways

**Why:** at the usual size the text is wider than its place on this screen.

**Do:** make the text smaller in [Stage appearance](stage-appearance.md#make-long-names-fit).

### Switches or lights are in the wrong places

**Why:** the pedal is set to the wrong model.

**Do:** choose the right one in **Maintenance**, **Pedal model** ([MIDI Captain Mini 6](mini6.md#change-the-model)).

### After the welcome, the app still says that no profile is selected

**Why:** the profile was made, and the pedal did not switch to it. The welcome says so when it happens; an app older than this guide never switched by itself.

**Do:** open the profile menu in the top bar and click the profile. The pedal restarts with it ([your first profile](first-profile.md)).

## Installing and updating

### The installation or update was interrupted

**Do:** open Bosun Desktop again. Connect the same Captain to the same USB port and choose **Restore backup** in the window that opens. If nothing had been written yet, the Captain is untouched: connect it and start again. See [updating](updating.md#if-it-stops).

### The update stops before it writes, with a message about USB access

**Why:** on some computers the Captain needs a driver or a permission while firmware is written.

**Do:** nothing was written: plug the Captain in again and it starts as before. The project's [firmware document](https://github.com/danmigdev/bosun-midi-captain/blob/main/docs/firmware-updates.md#direct-desktop-usb) says what Windows and Linux need.

### Where is the copy of my factory firmware?

The installer shows where it is, and **Show backup** opens the folder. Keep it. Your factory settings are in it; they are not turned into Bosun profiles.

### I want the original firmware back

Put the Captain in the state for writing firmware: **Maintenance**, **Enter bootloader**, or hold switch 1 (top left) alone for three seconds while you plug it in. Then follow PaintAudio's own instructions for your Captain model. Keeping and putting back what you had before Bosun is up to you: a fresh factory firmware is not the same as your old settings.

## Questions

### Can Android take the place of the Raspberry Pi?

Yes, with USB host (OTG) and a hub: it passes the MIDI, edits and shows Stage. It does not install firmware, and it does not share the Captain over a network as the Pi does.

### Do I need the Internet on stage?

No. You need it to download the apps and to set up a Pi. After that, playing and Stage work without it. Editing through the Pi needs your own network, the Pi's hotspot, or Bluetooth from Android: none of them needs the Internet.

### Can I set up the Captain without a Kemper?

Yes. Connect the Captain alone to the computer or the phone and choose **USB**.

### Can the Captain be on two devices at once?

No. Its USB port goes to one device. A Captain on a Raspberry Pi is reached through the Pi.
