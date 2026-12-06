# Install Bosun

This page puts the Bosun app on your computer and Bosun on your Captain. The Captain is installed once, from a computer, whatever setup you play with afterwards. Give it a quarter of an hour.

## 1. What you need

- A **PaintAudio MIDI Captain** with 10 switches. For the 6-switch model read [MIDI Captain Mini 6](mini6.md) first.
- A **computer**. The first installation was tried on Windows; see [what was tried](tested.md).
- A **USB cable that carries data**. A cable that only charges does not work.

::: warning
Installing Bosun replaces the Captain's firmware. Bosun saves and checks a complete copy of the original firmware and files before it writes anything, and shows you where the copy is. Keep that copy.
:::

## 2. Get the app

Download the newest release from the project's [releases page](https://github.com/danmigdev/bosun-midi-captain/releases).

| Your system | File | What to do |
| --- | --- | --- |
| Windows, 64 bit | `Bosun-<version>-portable-x64.zip` | Extract the whole ZIP and start `Bosun.exe`. It needs Microsoft's WebView2. |
| macOS, Apple Silicon | `.dmg` | Open it and copy Bosun to Applications. Not tried. |
| Linux, 64 bit | `.AppImage` | Make it executable, then open it. Not tried. |
| Android 10 or later | `bosun.apk` | Install the APK. See [Android](android.md). |

Android edits the pedal and shows Stage, but it does not install or update the Captain's firmware: that needs Bosun Desktop.

## 3. Connect the Captain to the computer

Connect the Captain's USB port **straight to the computer**. This is needed for the installation even if you will play with Android or a Raspberry Pi later. Close other programs that talk to the Captain, and unplug other boards of the same kind.

## 4. Install Bosun on the Captain

1. In the app, open **Setup guide**, **Prepare the Captain**, **Install Bosun firmware**. On the **Connect your pedal** screen the same window opens with **Install firmware →**.
2. Under **Captain to install**, choose your Captain.
3. Under **Captain model**, choose **MIDI Captain (10 switches)** or **MIDI Captain Mini 6 (6 switches)**.
4. Tick the line that says this is your Captain with its factory firmware, and press **Continue**.
5. Check the version that the window names, and press **Install**.
6. Bosun first saves the whole Captain on your computer (**Backing up the Captain**), then writes Bosun (**Installing firmware**), then checks it. **Leave the cable and the power alone, and keep the Captain on the same USB port.**
7. When the window says **Bosun installed**, press **Close**.

![Six steps of the first installation: the Captain is found, the model is chosen and confirmed, the question, the backup at 42 percent, the installation at 67 percent, and Bosun installed](images/install-steps.gif "The first installation in six pictures, in the app with a simulated pedal and a simulated installation: found, confirmed, the question, the backup, the installation, done.")

**Show backup** opens the folder of the copy. If the installation is interrupted, open Bosun Desktop again, connect the same Captain to the same USB port and choose **Restore backup**.

::: note If the Captain is not found
Bosun asks the Captain to restart for the installation by itself. If that does not work, follow the instructions that the window gives for your current firmware. More in [troubleshooting](troubleshooting.md#the-captain-is-not-found).
:::

## 5. Connect in the app

After the installation the app shows **Connect your pedal**. Leave **USB** chosen and press **Connect**; with the Captain plugged in, the app usually finds it by itself.

![The Connect your pedal screen: USB or Raspberry Pi (network), the Connect button, and the link Install firmware for a new pedal](images/connect.png "The connection screen of the app, with no pedal connected (simulated).")

The pedal has Bosun now, and no profile yet. Go on with [your first profile](first-profile.md).

## A Captain that has Bosun already

Do not install again: [update it](updating.md). An update keeps your profiles.

## Where to go next

- [Your first profile](first-profile.md).
- [Troubleshooting](troubleshooting.md), if the Captain is not found or the installation stopped.
