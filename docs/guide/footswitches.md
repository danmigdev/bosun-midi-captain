# Footswitches

In the **Editor** you decide what each switch of the Captain does while a patch is current: what it sends when you press it, what its light looks like, and what it is called on Stage and on the Captain's screen.

![The Editor with the patch CLEAN: the map of the pedal with a coloured light on switches 1 to 4 and up, the patch name and screen colour, and the list of the ten switches](images/editor.png "A patch in the Editor of the app, with a simulated pedal.")

## Read the page

- **Pedal map:** the Captain from above. A switch with a light and a name is in use in this patch.
- **Patch name** and **Screen color:** how the patch is called and in which colour its name is drawn on the Captain's screen.
- **On enter** and **On exit:** what is sent once when the patch becomes current, and once when you leave it. A Kemper patch normally loads its rig in **On enter**, and a new patch has its own rig there already ([patches](patches.md#make-a-patch)).
- **The list of switches:** one line each, with its mode, its label and its light. `unbound` means the switch does nothing in this patch.
- **Undo** and **Redo** take back and repeat your last changes.

On a Kemper profile, **Read current rig** reads the name of the rig that is loaded on the Kemper right now, to use as the patch's name. The editor never steps through your rigs by itself.

## Give a switch something to do

1. Click the line of a switch that says `unbound`, and press **+ Create binding**.
2. Choose the **Mode** (below), type a **Label**, and choose the colour of the light under **LED on**.
3. Under each action, choose what is sent in the list, for example **Kemper Player · Effect Slot On/Off**, and fill in what it asks for, such as the slot.
4. **+ add message** adds another thing to the same action; the red **×** removes one.
5. Press **Save**.

![The switch 2 open in the Editor: mode latched, label BOOST, the colours of the light on and off, and what it sends when it is turned on and off](images/switch-open.png "One switch open in the Editor of the app, with a simulated pedal: a latched switch for effect slot B.")

**Unbind switch** at the bottom of an open switch takes its action away again.

## The five modes

| Mode | What the switch does |
| --- | --- |
| `tap` | Sends its action once on each press. |
| `latched` | Goes on with one press and off with the next, with an action for each. The light shows which it is. |
| `momentary` | Sends one action when you press and another when you let go: on only while your foot is down. |
| `long_press_alt` | A short press sends one action, a long press another. |
| `double_tap` | One press sends one action, two quick presses another. |

The **?** beside **Mode** says the same in the app.

A latched switch has two lights: **LED on** and **LED off**. With **auto-momentary on hold**, a latched switch that you hold down behaves as a momentary one: it goes back when you let go. **Hold text (TFT)** is a word that the Captain's screen shows while you hold it.

How long a long press is, and how quick a double tap, are in **Settings**, **Switch behavior**.

![The Switch behavior part of Settings: the long press time, the double tap window, and auto-momentary on hold with its threshold](images/settings-switches.png "The Switch behavior part of Settings in the app, with a simulated pedal.")

## Use a switch setup again

**Save as snippet** in an open switch keeps its setup under a name on this computer or phone. On a switch that is still `unbound`, **Paste snippet…** puts a kept setup there.

## Try it without your feet

The **Simulate** tab shows the switches as buttons. Click one, or hold it, and the list below says what the switch would send. In **Model (offline)** nothing is sent; **Live (device)** mirrors the connected pedal instead: its switches, its lights and what it sends.

![The Simulate tab: the switches of the pedal as buttons, two of them lit, and below a list of what the two presses would send](images/simulate.png "The Simulate tab of the Editor in the app, with a simulated pedal: two switches were pressed.")

## For one patch only: the expression pedals

**Expression** in the Editor lets a patch send something else from an expression pedal than the rest of the profile does. Without it the patch uses what [Settings](expression-pedals.md) says.

## Where to go next

- [Quick setup](quick-setup.md): tuner, tap tempo and bank steps without choosing messages.
- [Banks and rig switches](banks.md): switches that load a rig in every patch.
- [Morph](stage-morph.md#a-footswitch-for-morph): a switch for the Kemper's Morph button.
