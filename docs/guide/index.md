# Bosun guide

Bosun is open-source firmware for the PaintAudio MIDI Captain, with an app for computers and Android. In the app you set up footswitches, banks, rigs, lights and expression pedals; on stage, Bosun Stage shows what your Kemper is doing on a screen you can read from where you stand. This guide goes through it one task at a time.

![Bosun Stage: the rig name ACOUSTIC, bank 1 and rig 1 at the top, the Morph bar, and two rows of five tiles for effects and rigs](images/stage.png "Stage in a wide window, with a simulated pedal.")

## Where to start

- **New to Bosun:** [choose your setup](choose-your-setup.md), [install Bosun](install.md), then make [your first profile](first-profile.md).
- **Bosun is on the pedal already:** see [the app at a glance](the-app.md), then [patches](patches.md) and [footswitches](footswitches.md).
- **You want to play:** open [Stage](stage.md).
- **Looking for one thing:** use the search at the top (the key `/` goes there), or the list below.
- **Something is wrong:** [troubleshooting](troubleshooting.md).

::: warning Before you install
Installing Bosun replaces the firmware of your Captain. Before anything is written, Bosun Desktop saves a complete copy of the original firmware and files on your computer and checks it. Your factory settings stay in that copy: they are not turned into Bosun profiles. Read [what was tried](tested.md) to see how far Bosun was tested.
:::

## What Bosun does

- **Your footswitches.** Each switch gets its own action for a press, a hold or a release, with a label and a colour ([footswitches](footswitches.md)).
- **A Kemper profile in one step.** Rig, effect and bank switches for every bank you use, without making each patch by hand ([starter layout](starter-layout.md)).
- **Ready-made setups.** Tuner, tap tempo, bank up and down in a few clicks, without knowing a MIDI message ([quick setup](quick-setup.md)).
- **Banks and rigs.** As many rigs in a bank as your device has, and switches that jump straight to a rig ([banks and rig switches](banks.md)).
- **Profiles.** One pedal, several devices or bands, each with its own patches ([profiles](profiles.md)).
- **Expression pedals.** Wah, volume or Morph from a pedal on the 10-switch Captain ([expression pedals](expression-pedals.md)).
- **The Captain's own screen.** What it shows, your logo at power-on, a screensaver ([the Captain's screen and lights](captain-screen.md)).
- **Setlists.** Your gig in song order, one switch to the next song ([setlists](setlists.md)).
- **Stage.** Rig names, effects, a tuner and Morph on a phone, a tablet, a computer or a Raspberry Pi display ([Stage](stage.md)).
- **With or without a cable.** USB, a Raspberry Pi on your network, or Android over Bluetooth ([ways to connect](connections.md)).
- **Safe changes.** Backups of your configuration, and updates that keep your profiles ([backups](backup.md), [updating](updating.md)).

![The Home page of the app: the pedal is online, the active profile is Live with 13 patches in 3 banks, and the current patch is ACOUSTIC](images/home.png "The app's Home page, with a simulated pedal.")

## What Bosun works with

- **Pedal:** the 10-switch PaintAudio MIDI Captain. The 6-switch [Mini 6](mini6.md) is supported experimentally and was not tried on a real one.
- **Kemper:** the Player is tested on hardware. [Head, Rack and Stage](kemper-profiler.md) are supported experimentally; their test on hardware is pending.
- **Anything else with MIDI:** a Generic MIDI profile.

The details, and what was not tried, are in [what was tried](tested.md).

## Every page

::: contents
:::

## What this guide describes

This guide is written for the release of Bosun that is named at the top of every page. Keep the app, the Captain's firmware and, if you use one, the Raspberry Pi on the same release. What each release changed is in the project's [release notes](https://github.com/danmigdev/bosun-midi-captain/releases).

The pictures and the short animations were made with the app itself and a **simulated pedal**. They show what the screen looks like; they are not a test of a pedal, of a Kemper or of a Raspberry Pi.
