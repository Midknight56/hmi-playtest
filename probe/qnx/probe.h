// SPDX-License-Identifier: Apache-2.0
#ifndef PLAYTEST_PROBE_H
#define PLAYTEST_PROBE_H
#include "../core/proto.h"
#include <screen/screen.h>

/* Backend functions return zero, or an errno value. A successful body is
 * malloc owned by the caller. Error paths leave no allocation with the caller. */
typedef struct { uint8_t *data; uint32_t length; } pp_body;
typedef struct { screen_context_t context; screen_display_t display; } pp_screen;
int pp_screen_open(pp_screen *screen);
void pp_screen_close(pp_screen *screen);
int pp_frame(pp_screen *screen, uint32_t since_id, pp_body *out);
int pp_wait(pp_screen *screen, uint32_t since_id, uint32_t timeout_ms, pp_body *out);
typedef struct { uint32_t kind, x, y, contact, value, flags; } pp_action;
int pp_inject(pp_screen *screen, const pp_action *action);
int pp_facts(uint32_t pid, uint32_t after_cursor, pp_body *out);
/* Fill a JSON array with matching notices/lines up to the given inclusive
 * cursor. 8-C owns the shared event cursor and the aggregation in pp_facts. */
int pp_crashes(uint32_t pid, uint32_t after, uint32_t through, pp_body *out);
int pp_logs(uint32_t pid, uint32_t after, uint32_t through, pp_body *out);
/* Register /dev/playprobe and serve it in a background thread. */
int pp_resmgr_start(pp_screen *screen);
#endif
