# Backups

Your profiles are worth an evening of work or more. A backup puts them in files on your computer or phone: every patch and every setting of a profile. Make one before you update, and whenever you have changed a lot.

## Two kinds of copies

- **A backup of your configuration** is what this page is about. You make it yourself, with **Export config…**. It holds profiles, and it can be put on any Captain with Bosun.
- **The complete copy of the Captain** is made by Bosun Desktop by itself before a [first installation](install.md) and before every [update over USB](updating.md). It is the way back when an installation goes wrong, and it is only for that one pedal.

One does not replace the other. Keep both.

## Export

1. Save your changes, then open **Maintenance**, **Backup & restore**.
2. Press **Export config…**.
3. Choose **All profiles**, or **Specific profiles** and tick them.
4. Press **Choose folder & export…** and pick a folder.

![The Backup and restore part of Maintenance, with the buttons Export config and Import config](images/backup.png "The Backup & restore part of Maintenance in the app, with a simulated pedal.")

Each profile goes into its own file, and each export into a new folder named with its date and time, so an older backup is never overwritten. When it is done, **Open folder** shows the files; on Android the app names the folder instead.

## Import

1. Open **Maintenance**, **Backup & restore**, and press **Import config…**.
2. Pick a backup file. The app says which profile it holds and how many patches.
3. Choose what to do with it:
   - **Create new profile** makes a new profile from the file, under the name you type. Your active profile is not touched, and the pedal restarts into the new one.
   - **Overwrite active profile** replaces the settings and patches of the active profile. The patches it had are lost.
4. Press **Create & restore** or **Overwrite & restore**.

Pick several files at once and each becomes a new profile of its own; the active profile is not touched.

On a pedal with no profile yet, an import makes the first one.

## From one Captain to another

A backup does not carry the [pedal model](mini6.md). A backup made on a 10-switch Captain can be imported on a Mini 6: what belongs to switches that the Mini 6 does not have is kept, and does nothing there.

## The rest of the Maintenance page

![The Maintenance page: live figures of the pedal, Backup and restore, USB firmware with the button Install firmware (USB), the pedal model, and Reboot with Reboot pedal and Enter bootloader](images/maintenance.png "The Maintenance page of the app, with a simulated pedal.")

- **Live stats:** how long the pedal has been on and how much it sent and received. Something to look at when you ask for help.
- **USB firmware** or **Update Bosun:** see [updating](updating.md).
- **Pedal model:** see [MIDI Captain Mini 6](mini6.md).
- **Reboot pedal** restarts the Captain. **Enter bootloader** puts it in the state in which firmware is written by hand; it erases nothing, and switching the Captain off and on brings Bosun back.

## Where to go next

- [Updating Bosun](updating.md).
- [Profiles](profiles.md).
