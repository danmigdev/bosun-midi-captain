#include "bosun/switch_fsm.h"

#include <assert.h>
#include <stdio.h>
#include <string.h>

static bosun_switch_result edge(bosun_switch_fsm *s, uint32_t now,
                                bool high, bosun_switch_mode mode) {
    assert(bosun_switch_poll(s, now, high, mode).edge == BOSUN_SWITCH_NO_EDGE);
    return bosun_switch_poll(s, now + 5, high, mode);
}

static void tap_and_debounce(void) {
    bosun_switch_fsm s; bosun_switch_init(&s, NULL);
    assert(!bosun_switch_poll(&s, 100, false, BOSUN_SWITCH_TAP).triggers);
    assert(!bosun_switch_poll(&s, 102, true, BOSUN_SWITCH_TAP).triggers);
    assert(!bosun_switch_poll(&s, 104, false, BOSUN_SWITCH_TAP).triggers);
    assert(!bosun_switch_poll(&s, 108, false, BOSUN_SWITCH_TAP).triggers);
    bosun_switch_result r = bosun_switch_poll(&s, 109, false, BOSUN_SWITCH_TAP);
    assert(r.edge == BOSUN_SWITCH_PRESS_EDGE && r.triggers == BOSUN_TRIGGER_PRESS);
    assert(!bosun_switch_poll(&s, 1000, false, BOSUN_SWITCH_TAP).triggers);
    r = edge(&s, 1010, true, BOSUN_SWITCH_TAP);
    assert(r.edge == BOSUN_SWITCH_RELEASE_EDGE && !r.triggers);
}

static void long_press_and_reset(void) {
    bosun_switch_fsm s; bosun_switch_init(&s, NULL);
    assert(!edge(&s, 100, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(!bosun_switch_poll(&s, 704, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(bosun_switch_poll(&s, 705, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers == BOSUN_TRIGGER_LONG_PRESS);
    bosun_switch_reset(&s); /* the action loads a new patch while still held */
    for (uint32_t now = 706; now < 900; ++now)
        assert(!bosun_switch_poll(&s, now, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(!edge(&s, 900, true, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(!edge(&s, 1000, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(edge(&s, 1100, true, BOSUN_SWITCH_LONG_PRESS_ALT).triggers == BOSUN_TRIGGER_PRESS);
}

static void momentary_hold(void) {
    bosun_switch_fsm s; bosun_switch_init(&s, NULL);
    assert(edge(&s, 100, false, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_ON);
    assert(!bosun_switch_momentary_active(&s, 604, BOSUN_SWITCH_LATCHED));
    assert(bosun_switch_momentary_active(&s, 605, BOSUN_SWITCH_LATCHED));
    assert(edge(&s, 700, true, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_OFF);
    assert(!s.latched_on);
    assert(edge(&s, 800, false, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_ON);
    assert(!edge(&s, 900, true, BOSUN_SWITCH_LATCHED).triggers && s.latched_on);
    assert(edge(&s, 1000, false, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_OFF);
    assert(edge(&s, 1600, true, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_ON);
    assert(s.latched_on); /* hold restores an initially ON switch, too */
    assert(edge(&s, 2000, false, BOSUN_SWITCH_MOMENTARY).triggers == BOSUN_TRIGGER_PRESS);
    assert(edge(&s, 2100, true, BOSUN_SWITCH_MOMENTARY).triggers == BOSUN_TRIGGER_RELEASE);
}

static void double_tap_and_wrap(void) {
    bosun_switch_fsm s; bosun_switch_init(&s, NULL);
    assert(!edge(&s, 100, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, 150, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!bosun_switch_poll(&s, 355, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(bosun_switch_poll(&s, 356, true, BOSUN_SWITCH_DOUBLE_TAP).triggers == BOSUN_TRIGGER_PRESS);
    assert(!edge(&s, 500, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, 550, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(edge(&s, 750, false, BOSUN_SWITCH_DOUBLE_TAP).triggers == BOSUN_TRIGGER_DOUBLE_TAP);
    assert(!edge(&s, 800, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!bosun_switch_poll(&s, 1200, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    bosun_switch_init(&s, NULL);
    assert(!edge(&s, UINT32_MAX - 100, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, UINT32_MAX - 50, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(bosun_switch_poll(&s, 155, true, BOSUN_SWITCH_DOUBLE_TAP).triggers == BOSUN_TRIGGER_PRESS);
    bosun_switch_init(&s, NULL);
    assert(edge(&s, UINT32_MAX - 2, false, BOSUN_SWITCH_TAP).triggers == BOSUN_TRIGGER_PRESS);
}

/* A footswitch shortcut takes over held switches: pending outcomes are
 * dropped, the release edges still arrive. */
static void cancel_gestures(void) {
    bosun_switch_fsm s; bosun_switch_init(&s, NULL);
    /* long_press_alt: no long press while held, no short press on release. */
    assert(!edge(&s, 100, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    bosun_switch_cancel(&s);
    for (uint32_t now = 106; now < 2000; ++now)
        assert(!bosun_switch_poll(&s, now, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    bosun_switch_result r = edge(&s, 2000, true, BOSUN_SWITCH_LONG_PRESS_ALT);
    assert(r.edge == BOSUN_SWITCH_RELEASE_EDGE && !r.triggers);
    /* Before its long press time, too; the next press is ordinary again. */
    assert(!edge(&s, 2100, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    bosun_switch_cancel(&s);
    assert(!edge(&s, 2200, true, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(!edge(&s, 2300, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(edge(&s, 2400, true, BOSUN_SWITCH_LONG_PRESS_ALT).triggers == BOSUN_TRIGGER_PRESS);
    assert(!edge(&s, 2500, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    assert(bosun_switch_poll(&s, 3105, false, BOSUN_SWITCH_LONG_PRESS_ALT).triggers == BOSUN_TRIGGER_LONG_PRESS);
    assert(!edge(&s, 3200, true, BOSUN_SWITCH_LONG_PRESS_ALT).triggers);
    /* double_tap: the pending single tap never fires; the next press opens a
     * new window instead of completing a double tap. */
    bosun_switch_init(&s, NULL);
    assert(!edge(&s, 100, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    bosun_switch_cancel(&s);
    for (uint32_t now = 106; now < 2000; ++now)
        assert(!bosun_switch_poll(&s, now, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, 2000, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, 2100, false, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!edge(&s, 2150, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(!bosun_switch_poll(&s, 2355, true, BOSUN_SWITCH_DOUBLE_TAP).triggers);
    assert(bosun_switch_poll(&s, 2356, true, BOSUN_SWITCH_DOUBLE_TAP).triggers == BOSUN_TRIGGER_PRESS);
    /* momentary: the release is still sent; tap: nothing follows the press. */
    bosun_switch_init(&s, NULL);
    assert(edge(&s, 100, false, BOSUN_SWITCH_MOMENTARY).triggers == BOSUN_TRIGGER_PRESS);
    bosun_switch_cancel(&s);
    assert(edge(&s, 2000, true, BOSUN_SWITCH_MOMENTARY).triggers == BOSUN_TRIGGER_RELEASE);
    assert(edge(&s, 2100, false, BOSUN_SWITCH_TAP).triggers == BOSUN_TRIGGER_PRESS);
    bosun_switch_cancel(&s);
    assert(!edge(&s, 4000, true, BOSUN_SWITCH_TAP).triggers);
    /* latched with auto momentary: returns as after any hold that long. */
    bosun_switch_init(&s, NULL);
    assert(edge(&s, 100, false, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_ON);
    bosun_switch_cancel(&s);
    assert(s.latched_on && bosun_switch_momentary_active(&s, 2000, BOSUN_SWITCH_LATCHED));
    assert(edge(&s, 2000, true, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_OFF && !s.latched_on);
    const bosun_switch_config slow = {600, 250, 5000, true};
    bosun_switch_init(&s, &slow);
    assert(edge(&s, 100, false, BOSUN_SWITCH_LATCHED).triggers == BOSUN_TRIGGER_TOGGLE_ON);
    bosun_switch_cancel(&s);
    assert(!edge(&s, 2000, true, BOSUN_SWITCH_LATCHED).triggers && s.latched_on);
    bosun_switch_cancel(NULL);
}

static void invalid_remote_modes(void) {
    bosun_switch_fsm state; bosun_switch_init(&state, NULL);
    bosun_switch_fsm original = state;
    uint8_t triggers = 255;
    assert(!bosun_switch_tap(&state, 100, (bosun_switch_mode)-1, &triggers));
    assert(!bosun_switch_tap(&state, 100, (bosun_switch_mode)6, &triggers));
    assert(triggers == 255 && !memcmp(&state, &original, sizeof state));
}

int main(void) {
    tap_and_debounce(); long_press_and_reset(); momentary_hold(); double_tap_and_wrap();
    invalid_remote_modes(); cancel_gestures();
    puts("switch FSM: bounce, tap, hold, long, reset, double-tap, wrap, cancel passed");
    return 0;
}
