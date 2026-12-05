/* SPDX-License-Identifier: GPL-3.0-or-later */
#include "bosun/shortcuts.h"

static const char *const names[BOSUN_SHORTCUT_COUNT] = {"bluetooth_pairing", "wifi_toggle"};

const char *bosun_shortcut_name(unsigned shortcut) {
    return shortcut < BOSUN_SHORTCUT_COUNT ? names[shortcut] : NULL;
}
uint32_t bosun_shortcut_hold_ms(const bosun_config_t *config) {
    const bosun_json_doc_t *doc = &config->device_doc;
    int32_t seconds = bosun_config_int(doc, bosun_json_get(doc, 0, "shortcuts"), "hold_seconds", 2);
    return (seconds >= 1 && seconds <= 10 ? (uint32_t)seconds : 2u) * 1000u;
}
/* An array of exactly two distinct switch names of the model, else 0. */
static uint16_t pair(const bosun_json_doc_t *doc, int list, const bosun_hardware_t *hardware) {
    if (list < 0 || doc->tokens[list].type != BOSUN_JSON_ARRAY || bosun_json_at(doc, list, 2) >= 0) return 0;
    uint16_t mask = 0;
    for (unsigned i = 0; i < 2; ++i) {
        char name[8];
        int index = bosun_json_string(doc, bosun_json_at(doc, list, i), name, sizeof name) ?
            bosun_hardware_switch_index(hardware, name) : -1;
        if (index < 0 || (mask & (1u << index))) return 0;
        mask |= (uint16_t)(1u << index);
    }
    return mask;
}
uint16_t bosun_shortcut_switches(const bosun_config_t *config, const bosun_hardware_t *hardware,
                                 unsigned shortcut) {
    if (shortcut >= BOSUN_SHORTCUT_COUNT) return 0;
    const bosun_json_doc_t *doc = &config->device_doc;
    int shortcuts = bosun_json_get(doc, 0, "shortcuts");
    uint16_t mask = pair(doc, bosun_json_get(doc, shortcuts, names[shortcut]), hardware);
    for (unsigned earlier = 0; mask && earlier < shortcut; ++earlier)
        if (mask == pair(doc, bosun_json_get(doc, shortcuts, names[earlier]), hardware)) return 0;
    return mask;
}
