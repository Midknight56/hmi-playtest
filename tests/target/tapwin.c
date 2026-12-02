// SPDX-License-Identifier: Apache-2.0
#include <screen/screen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define CHECK(call) do { if ((call) != 0) { perror(#call); exit(1); } } while (0)

int main(void) {
    screen_context_t ctx;
    screen_window_t win;
    screen_display_t display;
    screen_buffer_t buf;
    screen_event_t ev;
    int size[2], usage = SCREEN_USAGE_NATIVE, fmt = SCREEN_FORMAT_RGBA8888;
    int sensitivity = SCREEN_SENSITIVITY_ALWAYS;
    int visible = 1;
    setvbuf(stdout, NULL, _IOLBF, 0);
    CHECK(screen_create_context(&ctx, SCREEN_APPLICATION_CONTEXT));
    CHECK(screen_create_window(&win, ctx));
    CHECK(screen_get_window_property_pv(win, SCREEN_PROPERTY_DISPLAY, (void **)&display));
    CHECK(screen_get_display_property_iv(display, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_FORMAT, &fmt));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_USAGE, &usage));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_BUFFER_SIZE, size));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_SENSITIVITY, &sensitivity));
    CHECK(screen_create_window_buffers(win, 1));
    CHECK(screen_get_window_property_pv(win, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buf));
    const int background[] = {SCREEN_BLIT_COLOR, (int)0xff182028u, SCREEN_BLIT_END};
    const int target[] = {
        SCREEN_BLIT_DESTINATION_X, 16, SCREEN_BLIT_DESTINATION_Y, 32,
        SCREEN_BLIT_DESTINATION_WIDTH, 64, SCREEN_BLIT_DESTINATION_HEIGHT, 64,
        SCREEN_BLIT_COLOR, (int)0xff2060a0u, SCREEN_BLIT_END
    };
    CHECK(screen_fill(ctx, buf, background));
    CHECK(screen_fill(ctx, buf, target));
    CHECK(screen_set_window_property_iv(win, SCREEN_PROPERTY_VISIBLE, &visible));
    CHECK(screen_post_window(win, buf, 0, NULL, SCREEN_WAIT_IDLE));
    CHECK(screen_create_event(&ev));
    printf("READY %d %d\n", size[0], size[1]);
    for (;;) {
        int type, xy[2];
        CHECK(screen_get_event(ctx, ev, -1));
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_TYPE, &type));
        if (type == SCREEN_EVENT_MTOUCH_TOUCH || type == SCREEN_EVENT_MTOUCH_RELEASE) {
            CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_SOURCE_POSITION, xy));
            printf("%s %d %d\n", type == SCREEN_EVENT_MTOUCH_TOUCH ? "DOWN" : "UP", xy[0], xy[1]);
        }
    }
}
