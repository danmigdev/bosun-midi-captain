/* SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef BOSUN_SHORTCUTS_H
#define BOSUN_SHORTCUTS_H
#include "bosun/config.h"
#include "bosun/hardware.h"

/* Footswitch shortcuts: two switches held together ask the host (the Pi hub)
 * for one of its functions. The application detects them and the protocol
 * announces them. This file has no board dependency. */
typedef enum {
    BOSUN_SHORTCUT_BLUETOOTH_PAIRING, BOSUN_SHORTCUT_WIFI_TOGGLE, BOSUN_SHORTCUT_COUNT
} bosun_shortcut_t;

/* device.json shortcuts.hold_seconds (an integer 1..10; anything else reads as
 * the default 2), in milliseconds. */
uint32_t bosun_shortcut_hold_ms(const bosun_config_t *config);
/* Logical switch mask of shortcuts.<name>: exactly two distinct switch names
 * of hardware; anything else, [] included, is 0 (off). A pair an earlier
 * shortcut already names is off, so the same pair twice is Bluetooth pairing. */
uint16_t bosun_shortcut_switches(const bosun_config_t *config, const bosun_hardware_t *hardware,
                                 unsigned shortcut);
/* device.json key and wire name; NULL past the last shortcut. */
const char *bosun_shortcut_name(unsigned shortcut);
#endif
