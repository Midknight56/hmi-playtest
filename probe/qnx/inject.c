// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>
#include <limits.h>

int pp_inject(pp_screen *s, const pp_action *a) {
    int type;
    switch (a->kind) {
    case PP_DOWN: type = SCREEN_EVENT_MTOUCH_TOUCH; break;
    case PP_UP:   type = SCREEN_EVENT_MTOUCH_RELEASE; break;
    default: return ENOTSUP;
    }
    if (a->x > INT_MAX || a->y > INT_MAX || a->contact > INT_MAX) return EINVAL;
    int pos[] = {(int)a->x, (int)a->y}, contact = (int)a->contact;
    screen_event_t ev;
    if (screen_create_event(&ev)) return errno;
    int error = 0;
    if (screen_set_event_property_iv(ev, SCREEN_PROPERTY_TYPE, &type) ||
        screen_set_event_property_iv(ev, SCREEN_PROPERTY_TOUCH_ID, &contact) ||
        screen_set_event_property_iv(ev, SCREEN_PROPERTY_POSITION, pos) ||
        screen_set_event_property_iv(ev, SCREEN_PROPERTY_SOURCE_POSITION, pos) ||
        screen_inject_event(s->display, ev)) error = errno;
    screen_destroy_event(ev);
    return error;
}
