# Patches

A patch is one place on the Captain: a bank and a slot, such as `01/03`. It has a name, it can load a rig on your device when you step on it, and it says what every switch does while it is the current one. The **Patches** page shows all patches of the active profile.

![The Patches page: a filter field, a grid of three banks by five slots with patches such as ACOUSTIC, CLEAN and CRUNCH, two free places with a plus, and the buttons Save, Discard and Refresh list](images/patches.png "The Patches page of the app, with a simulated pedal that has thirteen patches.")

## Read the grid

- A row is a **bank** (`B01`, `B02`, …), a column is a **slot** in the bank. The grid has as many columns as [rigs in a bank](banks.md).
- A tile is a patch, with its place and its name. The tile with the frame and a dot is the patch that is live on the pedal.
- A tile with **+** is a free place.
- The field at the top filters the patches by name.

## Open a patch

Click its tile. The pedal changes to that patch, and the **Editor** opens with it. The arrows beside the title go to the patch before and the next.

## Make a patch

On a Kemper profile, the [starter layout](starter-layout.md) makes the patches of all your banks in one step. To make one patch:

1. Click a **+** in the grid. Or press **+ New patch**, which asks for the **Bank**, the **Slot** and the **Name**, and offers the first free place.
2. The Editor opens with the new patch. Type its **Patch name**.
3. Set up its switches ([footswitches](footswitches.md), [quick setup](quick-setup.md)).
4. Press **Save**.

A new patch starts with every switch `unbound`. On a Kemper Player profile, and on a PROFILER profile in Performance mode, it loads the rig of its own place: its **On enter** has the rig of its bank and slot already. On other profiles, **On enter** is empty until you fill it.

![Four steps: the grid with a free place, the new patch in the Editor, the name FUSION typed in, and the grid with the new tile](images/patch-new-steps.gif "A new patch in four pictures, in the app with a simulated pedal: the free place, the new patch, its name, saved.")

## Copy or delete a patch

Open the patch first. **Clone…** and **Delete…** act on the patch you opened.

- **Clone…** asks where to copy it to: **Bank**, **Slot** and **Name**. If that place has a patch already, the window says that it will be overwritten.
- **Delete…** asks once and then removes the patch from the pedal at once, with its changes that were not saved. It cannot be taken back. The last patch of a profile cannot be deleted.

## Save and discard

A second dot on a tile, a dot beside the patch's name in the Editor, and a number beside **Patches** in the navigation mean changes that are not saved yet.

- **Save** writes them to the pedal for good.
- **Discard** goes back to what was saved.
- **Refresh list** reads the list from the pedal again.

When you make many patches in one go, save from time to time: the pedal holds at most 128 patches with changes that are not saved.

## The same switches in every bank

The small lock above a column links that slot **across banks**: what you change on one patch of the column is applied to the patches at the same slot in the other banks. Press the lock to close it, and again to open it. Use it when slot 1 should behave the same in every bank. The Editor has the same lock as **Lock across banks**.

## How many

A profile can hold up to 625 patches, in banks 1 to 125 with up to ten slots each. That is a limit of the list, not a promise of 125 full banks of ten.

## Where to go next

- [Starter layout](starter-layout.md): the patches of a Kemper profile in one step.
- [Footswitches](footswitches.md): what a patch's switches do.
- [Banks and rig switches](banks.md): how many rigs a bank has, and switches that jump to a rig.
