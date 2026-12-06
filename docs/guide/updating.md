# Updating Bosun

Bosun has three parts that belong together: the app, the firmware on the Captain and, if you use one, the software on the Raspberry Pi. Keep them on the same release. Bosun Desktop carries the matching firmware with it, so an update starts with a new app.

## Before you start

1. Download the new release from the project's [releases page](https://github.com/danmigdev/bosun-midi-captain/releases) and start the new Bosun Desktop.
2. Save or discard the changes you have not saved.
3. [Export a backup](backup.md) of your configuration.

| Your Captain | How to update |
| --- | --- |
| Has Bosun, on the computer by USB | **Update firmware (USB)**, below. |
| Has Bosun, on a Raspberry Pi | **Update Bosun** through the Pi, below. |
| Still has its factory firmware | A [first installation](install.md). |

An update keeps your profiles. Android cannot do it: use Bosun Desktop.

## Over USB

When the app has a newer Bosun than the Captain, the top bar offers it.

![The top bar of the app with the green button Update firmware (USB)](images/update-offer.png "The top bar of the app offering an update, with a simulated pedal on an older release.")

1. Connect the Captain straight to the computer and connect in the app with **USB**.
2. Press **Update firmware (USB)** in the top bar.
3. Read what the window says, and press **Update**.
4. Bosun saves a complete copy of the Captain on your computer (**Backing up the Captain**), writes the new firmware (**Installing firmware**), restarts the Captain and checks the firmware and your settings. **Keep the Captain on the same USB port and the computer awake.** MIDI and Stage pause meanwhile.
5. When the window says **Bosun updated**, press **Close**. The app connects again.

![Four steps of an update over USB: the question with the versions, the backup, the installation at 58 percent, and Bosun updated](images/update-steps.gif "An update over USB in four pictures, in the app with a simulated pedal and a simulated update: the question, the backup, the installation, done.")

**Show backup** opens the folder of the copy. Keep the whole folder: it is the way back for this pedal.

To install the same release again, use **Maintenance**, **Install firmware (USB)**.

### If it stops

- **Original firmware restored** means that the update did not finish and that the Captain is as it was. Start again.
- If the cable came out, or the app or the computer stopped while it was writing: open Bosun Desktop again. It opens the recovery window by itself. Connect the **same Captain to the same USB port** and choose **Restore backup**.
- If it stopped before anything was written, the Captain is untouched: connect it and start again.

## Through a Raspberry Pi

The Captain stays on the Pi. Bosun Desktop updates the Pi's software first and the Captain's firmware after it.

![The top bar of the app with the green button Update Bosun and the two versions, from the older to the newer](images/update-pi-offer.png "The top bar of the app offering an update through a Raspberry Pi, with a simulated pedal and a simulated Pi on an older release.")

1. Connect Bosun Desktop to the Pi: **Raspberry Pi (network)**.
2. Press **Update Bosun** in the top bar, or in **Maintenance**.
3. Read what the window says, and press **Update**.
4. Keep the Pi and the Captain on until the app says that it is done. The Pi restarts on the way, and the app connects again by itself.

![The Update Bosun window: Bosun is updated on the Raspberry Pi and the pedal to the new release, the Pi first, with the profiles and settings backed up and kept](images/update-pi.png "The update window for a pedal behind a Raspberry Pi, in the app with a simulated pedal and a simulated Pi.")

Closing the app does not stop an update that has started. Connect to the same Pi again and press **Check Bosun update** to see where it is. Do not start a second one.

- **previous firmware restored** means that the update failed and that the Captain is as it was.
- **recovery required** means that it could not be put back by itself. Keep the backup and the place that the app shows, and do not try again before that is solved.

A Pi with Bosun 0.8.5 or older cannot update itself yet. The update window then shows a command from the Setup guide: run it once, and from then on the app updates the Pi.

## Android

Install the new `bosun.apk` over the old one. Update the Captain and the Pi with Bosun Desktop.

::: tried
For release 0.8.8, with a Raspberry Pi 3, a 10-switch Captain and a Kemper Player: the Pi and the Captain were updated from Bosun Desktop, and the Captain's firmware was installed again over USB. Recovery after an interrupted write was not tried on hardware. See [what was tried](tested.md).
:::

## Where to go next

- [Backups](backup.md).
- [Troubleshooting](troubleshooting.md).
