#include <errno.h>
#include <screen/screen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/keycodes.h>
#include <unistd.h>

#define CHECK(call) do { \
    if ((call) == -1) { \
        int error = errno; \
        fprintf(stderr, "%s: errno %d (%s)\n", #call, error, strerror(error)); \
        exit(EXIT_FAILURE); \
    } \
} while (0)

static void set_int(screen_event_t event, int property, int value)
{
    CHECK(screen_set_event_property_iv(event, property, &value));
}

static void send_event(screen_display_t display, int type, const int position[2], int value)
{
    screen_event_t event;
    CHECK(screen_create_event(&event));
    set_int(event, SCREEN_PROPERTY_TYPE, type);
    if (type == SCREEN_EVENT_KEYBOARD) {
        set_int(event, SCREEN_PROPERTY_SYM, 'a');
        set_int(event, SCREEN_PROPERTY_KEY_CAP, 'a');
        set_int(event, SCREEN_PROPERTY_FLAGS, KEY_SYM_VALID | KEY_CAP_VALID | value);
    } else {
        CHECK(screen_set_event_property_iv(event, SCREEN_PROPERTY_POSITION, position));
        CHECK(screen_set_event_property_iv(event, SCREEN_PROPERTY_SOURCE_POSITION, position));
        if (type == SCREEN_EVENT_POINTER) {
            set_int(event, SCREEN_PROPERTY_BUTTONS, value);
        } else {
            set_int(event, SCREEN_PROPERTY_TOUCH_ID, value);
        }
    }
    CHECK(screen_inject_event(display, event));
    CHECK(screen_destroy_event(event));
    usleep(50000);
}

static int coordinate(const char *text, int limit)
{
    char *end;
    errno = 0;
    long value = strtol(text, &end, 10);
    if (errno || end == text || *end != '\0' || value < 0 || value >= limit) {
        fprintf(stderr, "Coordinate out of range: %s\n", text);
        exit(EXIT_FAILURE);
    }
    return (int)value;
}

int main(int argc, char **argv)
{
    if (argc < 4 || argc % 2 != 0 ||
        (strcmp(argv[1], "provider") && strcmp(argv[1], "app"))) {
        fprintf(stderr, "Usage: %s provider|app x y [x y ...]\n", argv[0]);
        return EXIT_FAILURE;
    }

    int context_type = strcmp(argv[1], "provider") == 0
        ? SCREEN_INPUT_PROVIDER_CONTEXT : SCREEN_APPLICATION_CONTEXT;
    screen_context_t context;
    int display_count, size[2];
    CHECK(screen_create_context(&context, context_type));
    CHECK(screen_get_context_property_iv(context, SCREEN_PROPERTY_DISPLAY_COUNT, &display_count));
    if (display_count != 1) {
        fprintf(stderr, "Expected one display, got %d\n", display_count);
        return EXIT_FAILURE;
    }
    screen_display_t display;
    CHECK(screen_get_context_property_pv(context, SCREEN_PROPERTY_DISPLAYS, (void **)&display));
    CHECK(screen_get_display_property_iv(display, SCREEN_PROPERTY_SIZE, size));

    for (int i = 2; i < argc; i += 2) {
        int position[2] = {coordinate(argv[i], size[0] - 7), coordinate(argv[i + 1], size[1] - 5)};
        send_event(display, SCREEN_EVENT_MTOUCH_TOUCH, position, 0);
        position[0] += 7;
        position[1] += 5;
        send_event(display, SCREEN_EVENT_MTOUCH_MOVE, position, 0);
        send_event(display, SCREEN_EVENT_MTOUCH_RELEASE, position, 0);
    }

    const int center[2] = {size[0] / 2, size[1] / 2};
    send_event(display, SCREEN_EVENT_POINTER, center, SCREEN_LEFT_MOUSE_BUTTON);
    send_event(display, SCREEN_EVENT_POINTER, center, 0);
    send_event(display, SCREEN_EVENT_KEYBOARD, NULL, KEY_DOWN);
    send_event(display, SCREEN_EVENT_KEYBOARD, NULL, 0);
    printf("Injected %d touch sequences, one pointer click and one key press\n", (argc - 2) / 2);
    CHECK(screen_destroy_context(context));
    return EXIT_SUCCESS;
}
