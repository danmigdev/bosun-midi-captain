#include "bosun/application.h"
#include <stdio.h>
#include <string.h>

_Static_assert(BOSUN_APPLICATION_MIDI_BYTES >= BOSUN_MIDI_MAX_SYSEX + 2u,
               "A complete bounded SysEx must fit in each output queue");

static size_t bounded(size_t a, size_t b) { return a < b ? a : b; }

static bool expression_charge(void *context, uint8_t jack, bool high) {
    (void)context;
    return bosun_board_expression_charge(jack, high);
}

static bool expression_release(void *context, uint8_t jack) {
    (void)context;
    return bosun_board_expression_release(jack);
}

static bool expression_read(void *context, uint8_t jack, uint16_t *raw) {
    (void)context;
    *raw = bosun_board_expression_read(jack);
    return true;
}

static void expression_input(bosun_application_t *app) {
    uint8_t enabled = 0;
    /* A model without jacks never reads, charges or releases their GPIOs. */
    for (unsigned i = 0; i < 2 && i < app->runtime.hardware->expression_jacks; ++i) {
        /* Capture the ordinary value before the first charge; the runtime
         * movement gate must start at the pedal's real parked position. */
        if (!bosun_expression_presence_busy(&app->expression_presence, (uint8_t)(i + 1)))
            app->expression_raw[i] = bosun_board_expression_read((uint8_t)(i + 1));
        if (app->runtime.expression[i].enabled) enabled |= (uint8_t)(1u << i);
    }
    /* Protocol/storage work earlier in the tick can take time. Anchor GPIO
     * deadlines at this phase's actual start, not the older loop timestamp. */
    bosun_expression_presence_tick(&app->expression_presence, bosun_board_millis(), enabled);
    for (unsigned i = 0; i < 2; ++i)
        bosun_runtime_expression_present(&app->runtime, i + 1,
            bosun_expression_presence_present(&app->expression_presence, (uint8_t)(i + 1)));
}

static void midi_connections(bosun_application_t *app) {
    for (unsigned port = 0; port < 2; ++port) {
        bosun_application_midi_queue_t *queue = &app->midi[port];
        bool connected = bosun_board_midi_connected((bosun_midi_port_t)port);
        if (connected != queue->connected) {
            /* A USB cable loss starts a new MIDI stream, independent of CDC
             * DTR. Never replay the tail of a packet on a new USB session. */
            app->midi_abandoned += queue->count;
            queue->head = queue->count = 0;
            bosun_runtime_reset_midi_input(&app->runtime, (uint8_t)port);
            queue->connected = connected;
        }
    }
}

bool bosun_application_send_midi(void *context, const uint8_t *data, size_t length) {
    bosun_application_t *app = context;
    if (!app || !data || !length) return false;
    midi_connections(app);
    bool output = false;
    for (unsigned port = 0; port < 2; ++port) {
        const bosun_application_midi_queue_t *queue = &app->midi[port];
        if (!queue->connected) continue;
        output = true;
        if (length > BOSUN_APPLICATION_MIDI_BYTES - queue->count) {
            ++app->midi_rejected;
            return false;
        }
    }
    if (!output) { ++app->midi_rejected; return false; }
    for (unsigned port = 0; port < 2; ++port) {
        bosun_application_midi_queue_t *queue = &app->midi[port];
        if (!queue->connected) continue;
        size_t tail = (queue->head + queue->count) % BOSUN_APPLICATION_MIDI_BYTES;
        size_t first = bounded(length, BOSUN_APPLICATION_MIDI_BYTES - tail);
        memcpy(queue->bytes + tail, data, first);
        memcpy(queue->bytes, data + first, length - first);
        queue->count += (uint16_t)length;
    }
    return true;
}

static void flush_midi(bosun_application_t *app) {
    for (unsigned port = 0; port < 2; ++port) {
        bosun_application_midi_queue_t *queue = &app->midi[port];
        if (!queue->connected || !queue->count) continue;
        size_t length = bounded(queue->count, BOSUN_APPLICATION_MIDI_BYTES - queue->head);
        length = bounded(length, BOSUN_APPLICATION_IO_BYTES);
        size_t written = bosun_board_midi_write((bosun_midi_port_t)port,
                                               queue->bytes + queue->head, length);
        written = bounded(written, length);
        queue->head = (uint16_t)((queue->head + written) % BOSUN_APPLICATION_MIDI_BYTES);
        queue->count -= (uint16_t)written;
    }
}

static void reset_overrun(bosun_application_t *app) {
    uint32_t dropped = bosun_board_midi_rx_dropped();
    if (dropped != app->din_dropped) {
        bosun_runtime_reset_midi_input(&app->runtime, BOSUN_MIDI_DIN);
        app->din_dropped = dropped;
    }
}

static void receive_midi(bosun_application_t *app, uint32_t now) {
    uint8_t bytes[BOSUN_APPLICATION_IO_BYTES];
    for (unsigned port = 0; port < 2; ++port) {
        if (!app->midi[port].connected) continue;
        if (port == BOSUN_MIDI_DIN) reset_overrun(app);
        size_t length = bosun_board_midi_read((bosun_midi_port_t)port, bytes, sizeof bytes);
        /* The DMA read itself can discover an overrun. Reset before consuming
         * the surviving bytes so stale running status cannot join two streams. */
        if (port == BOSUN_MIDI_DIN) reset_overrun(app);
        if (length) bosun_runtime_feed_midi(&app->runtime, (uint8_t)port, bytes, length, now);
    }
}

static void flush_protocol(bosun_application_t *app) {
    size_t length;
    const uint8_t *bytes = bosun_protocol_output(&app->protocol, &length);
    if (length) bosun_protocol_consume_output(&app->protocol,
        bosun_board_data_write(bytes, bounded(length, BOSUN_APPLICATION_IO_BYTES)));
}

static void protocol_input(bosun_application_t *app, uint32_t now) {
    bool connected = bosun_board_usb_connected();
    uint32_t generation = bosun_board_usb_session_generation();
    if (connected != app->connected || generation != app->usb_session_generation) {
        app->connected = connected;
        app->usb_session_generation = generation;
        app->input_offset = app->input_length = 0;
        /* A complete fall/rise may have occurred inside one board_task.
         * Force a protocol reset even when the observed boolean stayed true. */
        bosun_protocol_session(&app->protocol, false);
        bosun_protocol_session(&app->protocol, connected);
    }
    if (!connected) return;
    flush_protocol(app);
    if (app->reboot_pending) return;
    if (!app->input_length) {
        app->input_length = bosun_board_data_read(app->input, sizeof app->input);
        app->input_offset = 0;
    }
    if (app->input_length) {
        size_t consumed = bosun_protocol_feed(&app->protocol,
            app->input + app->input_offset, app->input_length, now);
        app->input_offset += consumed;
        app->input_length -= consumed;
    }
}

static uint32_t color(const bosun_json_doc_t *doc, int token, uint32_t fallback) {
    char text[8];
    if (!bosun_json_string(doc, token, text, sizeof text) || strlen(text) != 7 || text[0] != '#')
        return fallback;
    uint32_t rgb = 0;
    for (unsigned i = 1; i < 7; ++i) {
        unsigned digit = (unsigned char)text[i];
        if (digit >= '0' && digit <= '9') digit -= '0';
        else if (digit >= 'a' && digit <= 'f') digit -= 'a' - 10;
        else if (digit >= 'A' && digit <= 'F') digit -= 'A' - 10;
        else return fallback;
        rgb = (rgb << 4) | digit;
    }
    return rgb;
}

static uint32_t scale(uint32_t rgb, unsigned amount) {
    uint32_t output = 0;
    for (unsigned shift = 0; shift < 24; shift += 8)
        output |= ((((rgb >> shift) & 255u) * amount + 127u) / 255u) << shift;
    return output;
}

static unsigned level(const bosun_json_doc_t *doc, int object, const char *key, unsigned fallback) {
    int32_t value = bosun_config_int(doc, object, key, (int32_t)fallback);
    return value < 0 ? 0u : value > 255 ? 255u : (unsigned)value;
}

static void render_leds(bosun_application_t *app, uint32_t now) {
    if (!app->led_started || (uint32_t)(now - app->led_ms) >= 20) {
        app->led_started = true; app->led_ms = now;
        const bosun_runtime_t *runtime = &app->runtime;
        const bosun_json_doc_t *device = &app->config.device_doc;
        const bosun_json_doc_t *patch = &app->config.patch_doc;
        int leds = bosun_json_get(device, 0, "leds");
        unsigned brightness = level(device, leds, "brightness", 64);
        unsigned dim = level(device, leds, "dim", 64);
        int nav = bosun_json_get(device, 0, "preset_navigation");
        int colors = bosun_json_get(device, nav, "bank_colors");
        char bank[8]; (void)snprintf(bank, sizeof bank, "%u", app->config.bank);
        uint32_t bank_color = color(device, bosun_json_get(device, colors, bank), 0x888888);
        const bosun_hardware_t *hardware = runtime->hardware;
        for (unsigned sw = 0; sw < hardware->switch_count; ++sw) {
            const bosun_runtime_binding_t *binding = &runtime->bindings[sw];
            uint32_t rgb = 0;
            if (binding->patch_token >= 0) {
                int led = bosun_json_get(patch, binding->patch_token, "led");
                rgb = color(patch, bosun_json_get(patch, led, "on"), 0);
                /* Only latched bindings dim when off; momentary/tap
                 * bindings keep their configured on colour. */
                bool active = runtime->switches[sw].latched_on;
                if (binding->mode == BOSUN_SWITCH_LATCHED && !active) {
                    uint32_t off = color(patch, bosun_json_get(patch, led, "off"), 0);
                    rgb = off ? off : scale(rgb, dim);
                }
            } else if (binding->preset_slot) {
                rgb = binding->preset_slot == app->config.slot ? bank_color : scale(bank_color, dim);
            }
            rgb = scale(rgb, brightness);
            /* The lower row's LED ring runs in reverse order (see LED_DUMP);
             * all three pixels get one colour, so the order does not matter. */
            for (unsigned pixel = 3 * sw; pixel < 3 * sw + 3; ++pixel) {
                if (app->leds[pixel] != rgb) { app->leds[pixel] = rgb; app->leds_dirty = true; }
            }
        }
        /* The board clocks the longest chain; a shorter one passes the dark
         * tail out of its last pixel. */
        for (unsigned pixel = hardware->led_count; pixel < BOSUN_LED_COUNT; ++pixel) {
            if (app->leds[pixel]) { app->leds[pixel] = 0; app->leds_dirty = true; }
        }
    }
    if (app->leds_dirty) {
        for (unsigned pixel = 0; pixel < BOSUN_LED_COUNT; ++pixel)
            bosun_board_leds_set((uint8_t)pixel, app->leds[pixel]);
        if (bosun_board_leds_show()) app->leds_dirty = false;
    }
}

static void console_status(bosun_application_t *app, uint32_t now) {
    if (!app->console_length && app->console_rx_pending) {
        app->console_rx_pending = false;
        bosun_board_usb_rx_diagnostics_t usb;
        if (bosun_board_usb_rx_diagnostics(&usb)) {
            int count = snprintf(app->console, sizeof app->console,
                "Bosun usb_rx usb_session=%lu arms=%lu arm_fail=%lu dcd_packets=%lu dcd_bytes=%lu dcd_fnv=%08lx cdc_packets=%lu cdc_bytes=%lu cdc_fnv=%08lx fifo_drop=%lu diag_err=%lu sie=%08lx sys_hz=%lu usb_hz=%lu\r\n",
                (unsigned long)usb.generation, (unsigned long)usb.arms, (unsigned long)usb.arm_failures,
                (unsigned long)usb.dcd_packets, (unsigned long)usb.dcd_bytes, (unsigned long)usb.dcd_fnv1a,
                (unsigned long)usb.cdc_packets, (unsigned long)usb.cdc_bytes, (unsigned long)usb.cdc_fnv1a,
                (unsigned long)usb.fifo_dropped_bytes, (unsigned long)usb.errors, (unsigned long)usb.sie_status,
                (unsigned long)usb.sys_hz, (unsigned long)usb.usb_hz);
            if (count > 0) app->console_length = bounded((size_t)count, sizeof app->console - 1);
            app->console_offset = 0;
        }
    } else if (!app->console_length && (uint32_t)(now - app->console_ms) >= 3000) {
        app->console_ms = now;
        bosun_board_usb_diagnostics_t usb;
        bosun_board_usb_diagnostics(&usb);
        int count = snprintf(app->console, sizeof app->console,
            "Bosun storage=%s boot=%u ticks=%lu rx=%lu tx=%lu rejected=%lu abandoned=%lu display=%u usbq=%u dinq=%u usb_session=%lu requests=%lu cdc_rx_bytes=%lu cdc_rx_fnv=%08lx cdc_tx_bytes=%lu cdc_tx_fnv=%08lx\r\n",
            bosun_store_ready() ? "ready" : "unavailable", (unsigned)app->boot_result,
            (unsigned long)app->ticks, (unsigned long)app->runtime.midi_rx_count,
            (unsigned long)app->runtime.midi_tx_count, (unsigned long)app->midi_rejected,
            (unsigned long)app->midi_abandoned, app->display.status,
            (unsigned)app->midi[0].count, (unsigned)app->midi[1].count,
            (unsigned long)usb.generation, (unsigned long)app->protocol.requests,
            (unsigned long)usb.rx_bytes, (unsigned long)usb.rx_fnv1a,
            (unsigned long)usb.tx_bytes, (unsigned long)usb.tx_fnv1a);
        if (count > 0) app->console_length = bounded((size_t)count, sizeof app->console - 1);
        app->console_offset = 0;
        /* Reuse the bounded buffer for a separate, immutable trace snapshot
         * after this line drains; do not delay the application for console. */
        app->console_rx_pending = true;
    }
    if (app->console_length) {
        size_t written = bosun_board_console_write((const uint8_t *)app->console + app->console_offset,
                                                   app->console_length);
        written = bounded(written, app->console_length);
        app->console_offset += written; app->console_length -= written;
    }
}

/* An update lock releases every switch, the press that wakes the screensaver
 * never reaches the runtime, and a fired shortcut releases its two switches.
 * Each stays ignored until it is let go, so none produces a press later.
 * Letting go must outlast the switch debounce, so contact bounce cannot
 * become a fresh press. */
static void switch_input(bosun_application_t *app, uint32_t now, bool locked, uint16_t pressed) {
    enum { SWITCH_DEBOUNCE_MS = 5 };
    uint16_t presses = (uint16_t)(pressed & ~app->switches_down & ~app->switches_ignored);
    if (locked) app->switches_ignored = UINT16_MAX;
    else if (app->saver_shown && presses) {
        /* Only a notice can be shown over the screensaver; the waking press
         * ends it too, as any press would. */
        app->switches_ignored |= presses; bosun_display_skip_logo(&app->display);
    }
    if ((pressed ^ app->switches_down) & app->switches_ignored) app->ignored_ms = now;
    else if (!locked && now - app->ignored_ms >= SWITCH_DEBOUNCE_MS) app->switches_ignored &= pressed;
    app->switches_down = pressed;
    /* Activity restarts the idle time and ends the screensaver; the lock holds both. */
    uint32_t view = bosun_runtime_view(&app->runtime);
    if (locked || presses || app->protocol.activity || view != app->saver_view) {
        app->saver_idle_ms = now; app->saver_shown = BOSUN_SCREENSAVER_OFF;
    }
    app->protocol.activity = false; app->saver_view = view;
}

/* Before the runtime sees this sample. A shortcut fires when exactly its two
 * switches have been held, with no other, for the hold time; once per hold
 * and never during the update lock, which spends the hold. Their own presses
 * reached the runtime without delay; firing cancels those gestures and
 * ignores both switches, so the runtime sees an ordinary release now and
 * letting go later does nothing. Switches ignored before (a screensaver wake)
 * have no gesture to cancel. */
static void shortcuts(bosun_application_t *app, uint32_t now, bool locked, uint16_t pressed) {
    if (app->shortcut_revision != app->config.revision) {
        app->shortcut_revision = app->config.revision;
        app->shortcut_hold_ms = bosun_shortcut_hold_ms(&app->config);
        for (unsigned i = 0; i < BOSUN_SHORTCUT_COUNT; ++i)
            app->shortcut_switches[i] = bosun_shortcut_switches(&app->config, app->runtime.hardware, i);
    }
    if (pressed != app->shortcut_held) {
        app->shortcut_held = pressed; app->shortcut_ms = now; app->shortcut_spent = false;
    }
    if (locked) app->shortcut_spent = true;
    if (app->shortcut_spent || !pressed || now - app->shortcut_ms < app->shortcut_hold_ms) return;
    unsigned shortcut = 0;
    while (shortcut < BOSUN_SHORTCUT_COUNT && app->shortcut_switches[shortcut] != pressed) ++shortcut;
    if (shortcut == BOSUN_SHORTCUT_COUNT) return;
    app->shortcut_spent = true;
    bosun_runtime_cancel_switches(&app->runtime, (uint16_t)(pressed & ~app->switches_ignored));
    app->switches_ignored |= pressed;
    /* The protocol keeps the event until TX is free; without a host nobody
     * would act on it, so the player is told on the TFT instead. */
    if (app->protocol.connected) app->protocol.shortcuts |= (uint8_t)(1u << shortcut);
    else bosun_display_notice(&app->display, "Not connected", 2000);
}

static void engage(bosun_application_t *app, uint32_t now, unsigned effect) {
    app->saver_mix = effect == BOSUN_SCREENSAVER_MIX;
    app->saver_shown = (uint8_t)(app->saver_mix ? BOSUN_SCREENSAVER_BOUNCE : effect);
    app->saver_ms = now;
}

/* After the lock and logo requests of this tick: a SCREENSAVER_START preview
 * replaces any logo; the idle time does not run during the lock or a logo.
 * Mix moves on every minute. Each configuration change rereads the settings,
 * so a saved change to them applies at once. */
static void screensaver(bosun_application_t *app, uint32_t now, bool locked) {
    unsigned request = app->protocol.screensaver_start;
    app->protocol.screensaver_start = 0;
    if (app->saver_revision != app->config.revision) {
        app->saver_revision = app->config.revision;
        app->saver_minutes = (uint8_t)bosun_screensaver_minutes(&app->config);
    }
    if (request && !locked) {
        bosun_display_skip_logo(&app->display);
        engage(app, now, request);
    } else if (locked || bosun_display_logo_active(&app->display)) {
        app->saver_idle_ms = now;
    } else if (!app->saver_shown) {
        if (app->saver_minutes && now - app->saver_idle_ms >= app->saver_minutes * 60000u)
            engage(app, now, bosun_screensaver_effect(&app->config));
    } else if (app->saver_mix && now - app->saver_ms >= 60000u) {
        app->saver_shown = (uint8_t)(app->saver_shown % BOSUN_SCREENSAVER_DRIFT + 1u);
        app->saver_ms = now;
    }
    app->protocol.screensaver = app->saver_shown;
    bosun_display_screensaver(&app->display, app->saver_shown);
}

bool bosun_application_init(bosun_application_t *app, const char *host_root) {
    if (!app) return false;
    memset(app, 0, sizeof *app);
    if (!bosun_board_init(NULL)) return false;
    (void)bosun_store_mount(host_root); /* Deliberately no format/fallback write. */
    bool hardware_configured = false;
    const bosun_hardware_t *hardware = bosun_hardware_load(&hardware_configured);
    bosun_config_set_expression_jacks(hardware->expression_jacks);
    app->boot_result = bosun_config_init(&app->config);
    bosun_runtime_init(&app->runtime, &app->config, bosun_application_send_midi, app);
    bosun_runtime_set_hardware(&app->runtime, hardware);
    app->startup_action_pending = app->boot_result == BOSUN_STORE_OK &&
        app->config.has_patch && !app->runtime.kemper_enabled;
    bosun_protocol_init(&app->protocol, &app->runtime);
    app->protocol.hardware_configured = hardware_configured;
    app->protocol.read_led = bosun_board_leds_get;
    app->protocol.read_switches = bosun_board_switches;
    bosun_display_init(&app->display);
    const bosun_expression_presence_backend_t presence_backend = {
        expression_charge, expression_release, expression_read
    };
    bosun_expression_presence_init(&app->expression_presence, &presence_backend, app);
    app->leds_dirty = true;
    /* Read the screensaver and shortcut settings on the first tick. */
    app->saver_revision = app->shortcut_revision = app->config.revision - 1u;
    app->console_ms = bosun_board_millis() - 3000u;
    return bosun_board_watchdog_enable(8000);
}

void bosun_application_tick(bosun_application_t *app) {
    bosun_board_task();
    uint32_t now = bosun_board_millis();
    ++app->ticks;
    if (app->startup_action_pending) {
        app->startup_action_pending = false;
        /* Generic targets run the initial on_enter once at boot;
         * Kemper's authoritative rig must never be overwritten at boot.
         * Queue before processing user commands, execute during runtime_tick. */
        int action = bosun_json_get(&app->config.patch_doc, 0, "on_enter");
        if (action >= 0) (void)bosun_runtime_action(&app->runtime, &app->config.patch_doc, action);
    }
    midi_connections(app);
    flush_midi(app);
    receive_midi(app, now);
    protocol_input(app, now);
    if (app->runtime.config_revision != app->config.revision ||
        app->runtime.patch_revision != app->config.patch_revision)
        bosun_runtime_config_changed(&app->runtime);
    expression_input(app);
    bool locked = bosun_protocol_update_locked(&app->protocol, now);
    uint16_t pressed = bosun_hardware_logical_mask(app->runtime.hardware, bosun_board_switches());
    switch_input(app, now, locked, pressed);
    shortcuts(app, now, locked, pressed);
    bosun_runtime_tick(&app->runtime, now, (uint16_t)(pressed & ~app->switches_ignored),
                       app->expression_raw[0], app->expression_raw[1]);
    bosun_config_tick(&app->config, now);
    flush_midi(app);
    if (!app->input_length && !app->reboot_pending) bosun_protocol_tick(&app->protocol, now);
    if (app->connected) flush_protocol(app);
    render_leds(app, now);
    bosun_display_updating(&app->display, locked);
    if (app->protocol.logo_preview) {
        app->protocol.logo_preview = false;
        bosun_display_logo(&app->display, 3000);
    }
    if (app->protocol.notice_seconds) {
        bosun_display_notice(&app->display, app->protocol.notice, (uint16_t)(app->protocol.notice_seconds * 1000u));
        app->protocol.notice_seconds = 0;
    }
    /* A new debounced press ends a startup logo, preview or notice; MIDI never
     * does, nor does a switch already held when one appears: a notice can
     * answer a shortcut that is still held, or arrive while a switch is. */
    uint16_t debounced = 0;
    for (unsigned sw = 0; sw < app->runtime.hardware->switch_count; ++sw)
        if (!app->runtime.switches[sw].stable) debounced |= (uint16_t)(1u << sw);
    if (debounced & ~app->switches_debounced) bosun_display_skip_logo(&app->display);
    app->switches_debounced = debounced;
    screensaver(app, now, locked);
    char hold_effect[129];
    bosun_runtime_hold_effect(&app->runtime, hold_effect, sizeof hold_effect);
    (void)bosun_display_render(&app->display, &app->config,
        app->runtime.kemper_enabled ? &app->runtime.kemper.state : NULL, hold_effect, now);
    console_status(app, now);
    bosun_board_watchdog_feed();
    if (app->protocol.reboot_requested && !app->reboot_pending) {
        app->reboot_pending = true; app->reboot_ms = now;
        app->reboot_bootloader = app->protocol.reboot_bootloader;
    }
    if (app->reboot_pending) {
        size_t remaining; (void)bosun_protocol_output(&app->protocol, &remaining);
        /* Allow the ACK to drain; a vanished client cannot postpone an
         * accepted reboot or change its mode by opening a new CDC session. */
        if ((!remaining && (uint32_t)(now - app->reboot_ms) >= 100) ||
            (uint32_t)(now - app->reboot_ms) >= 1000) bosun_board_reboot(app->reboot_bootloader);
    }
}
