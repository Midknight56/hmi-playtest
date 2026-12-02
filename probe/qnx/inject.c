// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>
#include <limits.h>
#include <sys/keycodes.h>

static int set_int(screen_event_t event, int property, int value) {
    return screen_set_event_property_iv(event, property, &value);
}

int pp_inject(pp_screen *s, const pp_action *a) {
    int type;
    switch (a->kind) {
    case PP_DOWN: type = SCREEN_EVENT_MTOUCH_TOUCH; break;
    case PP_MOVE: type = SCREEN_EVENT_MTOUCH_MOVE; break;
    case PP_UP:   type = SCREEN_EVENT_MTOUCH_RELEASE; break;
    case PP_POINTER: type = SCREEN_EVENT_POINTER; break;
    case PP_KEY: type = SCREEN_EVENT_KEYBOARD; break;
    default: return ENOTSUP;
    }
    if (a->x > INT_MAX || a->y > INT_MAX || a->contact > INT_MAX ||
        a->value > INT_MAX || (a->kind == PP_KEY && (a->flags & ~1u))) return EINVAL;
    int pos[] = {(int)a->x, (int)a->y};
    screen_event_t ev;
    if (screen_create_event(&ev)) return errno;
    int failed = set_int(ev, SCREEN_PROPERTY_TYPE, type);
    if (!failed && type == SCREEN_EVENT_KEYBOARD) {
        int flags = KEY_SYM_VALID | KEY_CAP_VALID | (a->flags ? KEY_DOWN : 0);
        failed = set_int(ev, SCREEN_PROPERTY_SYM, (int)a->value) ||
                 set_int(ev, SCREEN_PROPERTY_KEY_CAP, (int)a->value) ||
                 set_int(ev, SCREEN_PROPERTY_FLAGS, flags);
    } else if (!failed) {
        failed = screen_set_event_property_iv(ev, SCREEN_PROPERTY_POSITION, pos) ||
                 screen_set_event_property_iv(ev, SCREEN_PROPERTY_SOURCE_POSITION, pos);
        if (!failed && type == SCREEN_EVENT_POINTER) {
            int flags = SCREEN_FLAG_POSITION_VALID | SCREEN_FLAG_SOURCE_POSITION_VALID;
            failed = set_int(ev, SCREEN_PROPERTY_BUTTONS, (int)a->value) ||
                     set_int(ev, SCREEN_PROPERTY_FLAGS, flags);
        } else if (!failed) {
            failed = set_int(ev, SCREEN_PROPERTY_TOUCH_ID, (int)a->contact);
        }
    }
    if (!failed) failed = screen_inject_event(s->display, ev);
    int error = failed ? errno : 0;
    screen_destroy_event(ev);
    return error;
}
