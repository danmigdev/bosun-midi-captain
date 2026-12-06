# Bluetooth and Wi-Fi with a Pi

On a stage there is often no router. A phone can still reach the Captain through the Raspberry Pi: over Bluetooth, or over a Wi-Fi network that the Pi makes itself. This page also has the two footswitch shortcuts for the Pi, and the icons that Stage shows for it.

## Android over Bluetooth

It needs a Pi with Bluetooth, such as a Pi 3, 4, 5 or Zero 2 W, and Bosun on Android.

1. **Start or restart the Pi.** For five minutes after it has started, it can be seen by phones and takes new ones.
2. **Pair it.** In Android's **Bluetooth settings**, pair the Pi. It is listed under its name, such as **bosun**. Confirm the question.
3. **Connect.** In Bosun, choose **Raspberry Pi (Bluetooth)**, tap the Pi, which is marked **Bosun hub**, and press **Connect**. Android 12 and later first ask you to allow **Nearby devices**.

![The connection screen on a phone with Raspberry Pi (Bluetooth) chosen: the buttons Refresh and Bluetooth settings, and the paired devices with bosun marked Bosun hub and selected](images/connect-bluetooth.png "The connection screen of the app on a phone, with simulated paired devices: the Raspberry Pi is the one marked Bosun hub.")

After that the phone connects at any time without pairing again, and the app remembers the Pi. **Bluetooth settings** on the connection screen opens Android's own settings; **Refresh** reads the paired devices again.

- Only paired phones can connect, and the link is encrypted.
- Stay in range: about 10 metres, less through walls or a crowd.
- Over Bluetooth the app edits as it does over the network. Stage in a browser and [updates](updating.md) need the network.

To pair another phone later, open the five minutes again with the **Bluetooth pairing** shortcut below, or restart the Pi.

## The Pi's Wi-Fi from the app

Connected to the Pi, over the network or over Bluetooth, open **Settings**, **Raspberry Pi Wi-Fi**. The first line says how the Pi's Wi-Fi is set up now.

| Choice | What the Pi does |
| --- | --- |
| **Hotspot** | Makes its own Wi-Fi network, with the name, password and country you give. Phones and tablets join it to reach Bosun. |
| **Home Wi-Fi** | Joins a network that is there, with its name and password. |
| **Off** | Uses no Wi-Fi. A network cable and Bluetooth go on working. |

![The Raspberry Pi Wi-Fi part of Settings: the hotspot Bosun Stage is on, with the choices Hotspot, Home Wi-Fi and Off, the hotspot's name, password and country, and the buttons Apply and Refresh](images/settings-pi-wifi.png "The Raspberry Pi Wi-Fi part of Settings in the app, with a simulated pedal behind a simulated Raspberry Pi.")

1. Choose **Hotspot**, **Home Wi-Fi** or **Off**.
2. Fill in the name and the password. A password has 8 to 63 characters. Leave it empty to keep the one that is stored. The **Country** is the two-letter code of where you play, such as `IT` or `US`.
3. Press **Apply…** and confirm. A change takes from a few seconds to about a minute.

If the new setting does not work, for example with a wrong password, the Pi goes back to the Wi-Fi it had, and the app says why. A network cable and Bluetooth are never changed.

::: warning
A phone that reaches the Pi over the very Wi-Fi you are changing loses its connection. Connect again over the new network, or make the change over Bluetooth to watch it happen.
:::

On the Pi's hotspot, the Pi's address is `10.42.0.1`. Your phone may say that this Wi-Fi has no Internet: stay on it.

## Two shortcuts on the Captain

Two things on the Pi can be done with your feet, with no app at hand. Each is a pair of switches that you hold together.

1. Open **Settings**, **Footswitch shortcuts**, with the Captain on a Raspberry Pi.
2. For **Bluetooth pairing** and for **Wi-Fi on/off**, choose two switches each. Both shortcuts are off until you do.
3. Set the **Hold time (seconds)** if 2 seconds is not what you want, and press **Save settings**.

![The Footswitch shortcuts part of Settings: hold time 2 seconds, Bluetooth pairing on the switches A and B, Wi-Fi on/off on C and D](images/settings-shortcuts.png "The Footswitch shortcuts part of Settings in the app, with a simulated pedal behind a simulated Raspberry Pi.")

To use one, hold its two switches together, and no other, for the hold time. The Captain's screen says what happened:

| Shortcut | What the Pi does | The Captain's screen says |
| --- | --- | --- |
| **Bluetooth pairing** | Takes new phones for five minutes again, as after a start. | `Pairing open 5 min`, or `No Bluetooth` while the Pi's Bluetooth is not ready. |
| **Wi-Fi on/off** | Turns its Wi-Fi off, or back on as it was set up. | `Wi-Fi switching...`, then `Wi-Fi off` or `Wi-Fi on`. `Wi-Fi error` if it did not work and nothing changed; `Wi-Fi busy` while another change runs. |

Without a Pi the screen says `Not connected`, and nothing changes.

The two switches still do their own job when you press them, so choose two whose press does no harm. What would follow a hold, such as their long press, does not happen.

Turning the Wi-Fi off cuts everything that reaches the Pi over Wi-Fi, phones on its hotspot too. A network cable and Bluetooth stay.

## The icons on Stage

With a Raspberry Pi, Stage shows the Pi's Bluetooth and Wi-Fi as small icons beside its buttons: on the Pi's display, in a browser, and in the app connected through the Pi. They show a state; they are not buttons.

![The top right corner of Stage: VOL, then a Bluetooth icon with the badge 4m and a hotspot icon, then the X and the appearance button](images/stage-icons.png "The Raspberry Pi's icons on Stage, with a simulated pedal and a simulated Pi: Bluetooth with four minutes of pairing left, and the hotspot.")

- **Bluetooth:** the Pi takes the app over Bluetooth. A badge under it counts the minutes left while the Pi takes new phones, such as **4m**.
- **Hotspot**, a mast: the Pi makes its own Wi-Fi network.
- **Wi-Fi**, a fan: the Pi is on a home network.

An icon turns green while a device uses Bosun through it. An icon is there only while its radio is on and working; over USB, where there is no Pi, there is none.

## If the Pi cannot be reached after a Wi-Fi change

- Connect with a network cable, or from Android over Bluetooth, and choose another setting in the app.
- Or turn the Wi-Fi off and on with the **Wi-Fi on/off** shortcut: it comes back as it was before it was turned off.

More in [troubleshooting](troubleshooting.md#the-raspberry-pi-is-not-found).

::: tried
With a Raspberry Pi 3, a 10-switch Captain, a Kemper Player and a Pixel 8 Pro, release 0.8.8 was tried for: pairing the phone and editing over Bluetooth; the Wi-Fi shortcut turning the hotspot off and on; the icons on the Pi's display with the phone on the hotspot. Not tried on hardware: the Bluetooth pairing shortcut, the `Wi-Fi switching...` notice, Wi-Fi changes from the app such as renaming the hotspot or joining a home network, and Bluetooth on Android 10 and 11. Those are covered by automatic tests only.
:::

## Where to go next

- [Android](android.md).
- [Raspberry Pi](raspberry-pi.md).
