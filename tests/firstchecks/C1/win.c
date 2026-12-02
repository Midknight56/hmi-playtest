#include <errno.h>
#include <screen/screen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/keycodes.h>

#define CHECK(call) do { \
    if ((call) == -1) { \
        int error = errno; \
        fprintf(stderr, "%s: errno %d (%s)\n", #call, error, strerror(error)); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

static int event_int(screen_event_t event, int property)
{
    int value;
    CHECK(screen_get_event_property_iv(event, property, &value));
    return value;
}

static void log_event(screen_event_t event)
{
    int type = event_int(event, SCREEN_PROPERTY_TYPE);
    int position[2] = {-1, -1};
    int id = -1, buttons = -1, sym = -1;
    const char *kind;

    switch (type) {
    case SCREEN_EVENT_MTOUCH_TOUCH:
        kind = "down";
        break;
    case SCREEN_EVENT_MTOUCH_MOVE:
        kind = "move";
        break;
    case SCREEN_EVENT_MTOUCH_RELEASE:
        kind = "up";
        break;
    case SCREEN_EVENT_POINTER:
        kind = "pointer";
        break;
    case SCREEN_EVENT_KEYBOARD:
        kind = event_int(event, SCREEN_PROPERTY_FLAGS) & KEY_DOWN ? "key-down" : "key-up";
        sym = event_int(event, SCREEN_PROPERTY_SYM);
        break;
    default:
        printf("EVENT %d %d %d %d %d %d\n", type, id, position[0], position[1], buttons, sym);
        return;
    }

    if (type != SCREEN_EVENT_KEYBOARD) {
        CHECK(screen_get_event_property_iv(event, SCREEN_PROPERTY_SOURCE_POSITION, position));
        buttons = event_int(event, SCREEN_PROPERTY_BUTTONS);
        if (type != SCREEN_EVENT_POINTER) {
            id = event_int(event, SCREEN_PROPERTY_TOUCH_ID);
        }
    }
    printf("INPUT %s %d %d %d %d %d\n", kind, id, position[0], position[1], buttons, sym);
}

int main(void)
{
    screen_context_t context;
    screen_window_t window;
    screen_display_t display;
    screen_buffer_t buffer;
    screen_event_t event;
    int size[2], stride;
    const int origin[2] = {0, 0};
    const int format = SCREEN_FORMAT_RGBA8888;
    const int usage = SCREEN_USAGE_WRITE;
    const int sensitivity = SCREEN_SENSITIVITY_ALWAYS;
    const int visible = 1;
    void *pixels;

    setvbuf(stdout, NULL, _IOLBF, 0);
    CHECK(screen_create_context(&context, SCREEN_APPLICATION_CONTEXT));
    CHECK(screen_create_window(&window, context));
    CHECK(screen_get_window_property_pv(window, SCREEN_PROPERTY_DISPLAY, (void **)&display));
    CHECK(screen_get_display_property_iv(display, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_POSITION, origin));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_BUFFER_SIZE, size));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_USAGE, &usage));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_FORMAT, &format));
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_SENSITIVITY, &sensitivity));
    CHECK(screen_create_window_buffers(window, 1));
    CHECK(screen_get_window_property_pv(window, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buffer));
    CHECK(screen_get_buffer_property_pv(buffer, SCREEN_PROPERTY_POINTER, &pixels));
    CHECK(screen_get_buffer_property_iv(buffer, SCREEN_PROPERTY_STRIDE, &stride));

    for (int y = 0; y < size[1]; ++y) {
        unsigned char *row = (unsigned char *)pixels + y * stride;
        for (int x = 0; x < size[0]; ++x) {
            int grid_line = (x % 128 < 2 || y % 128 < 2);
            row[4 * x + 0] = grid_line ? 148 : 38;
            row[4 * x + 1] = grid_line ? 208 : 75;
            row[4 * x + 2] = grid_line ? 220 : 100;
            row[4 * x + 3] = 255;
        }
    }

    int rect[4] = {0, 0, size[0], size[1]};
    CHECK(screen_set_window_property_iv(window, SCREEN_PROPERTY_VISIBLE, &visible));
    CHECK(screen_post_window(window, buffer, 1, rect, 0));
    CHECK(screen_create_event(&event));
    printf("READY %d %d\n", size[0], size[1]);

    for (;;) {
        CHECK(screen_get_event(context, event, -1));
        log_event(event);
    }
}
