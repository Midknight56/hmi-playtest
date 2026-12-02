// SPDX-License-Identifier: Apache-2.0
#include <screen/screen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/keycodes.h>

#ifdef TAPWIN_DEVICE_TEST
#include "../../probe/core/proto.h"
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#endif

#define CHECK(call) do { if ((call) != 0) { perror(#call); exit(1); } } while (0)

#ifdef TAPWIN_DEVICE_TEST
static void require(int ok, const char *message) {
    if (!ok) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(EXIT_FAILURE);
    }
}

static void read_all(int fd, uint8_t *bytes, size_t length) {
    while (length) {
        ssize_t count = read(fd, bytes, length > 8192 ? 8192 : length);
        if (count == -1 && errno == EINTR) continue;
        require(count > 0, "device reply ended early");
        bytes += count;
        length -= (size_t)count;
    }
}

static pp_header request(int fd, uint16_t kind, uint16_t reply, uint32_t sequence,
                         const uint32_t *words, uint32_t count) {
    uint8_t bytes[PP_HEADER_SIZE + 24];
    pp_header header = {kind, 4 * count, sequence};
    require(pp_encode(bytes, &header) == 0, "encode device request");
    for (uint32_t i = 0; i < count; ++i) pp_put32(bytes + PP_HEADER_SIZE + 4*i, words[i]);
    ssize_t written = write(fd, bytes, PP_HEADER_SIZE + 4 * count);
    if (written < 0) perror("write /dev/playprobe");
    require(written == (ssize_t)(PP_HEADER_SIZE + 4 * count), "write device request");
    read_all(fd, bytes, PP_HEADER_SIZE);
    require(pp_decode(bytes, &header) == 0 && header.sequence == sequence, "device reply header");
    if (header.type == PP_ERROR && reply != PP_ERROR) {
        uint8_t error[129] = {0};
        require(header.length >= 4 && header.length < sizeof error, "device error body");
        read_all(fd, error, header.length);
        fprintf(stderr, "FAIL: device request %u returned %u (%s)\n",
                kind, pp_get32(error), (char *)error + 4);
        exit(EXIT_FAILURE);
    }
    require(header.type == reply, "device reply type");
    return header;
}

int main(int argc, char **argv) {
    setvbuf(stdout, NULL, _IOLBF, 0);
    require(argc == 2, "expected status or wait");
    int fd = open("/dev/playprobe", O_RDWR);
    if (fd < 0) perror("open /dev/playprobe");
    require(fd >= 0, "open local device");
    int peer = open("/dev/playprobe", O_RDWR);
    require(peer >= 0, "open second device descriptor");
    require(request(fd, PP_HELLO, PP_HELLO, 1, NULL, 0).length == 0, "device status");
    require(request(peer, PP_HELLO, PP_HELLO, 2, NULL, 0).length == 0, "independent device status");
    CHECK(close(peer));
    uint32_t params[] = {0, 0};
    pp_header bad = request(fd, PP_GET_FRAME, PP_ERROR, 3, NULL, 0);
    uint8_t error[128];
    require(bad.length >= 4 && bad.length <= sizeof error, "malformed request reply length");
    read_all(fd, error, bad.length);
    require(pp_get32(error) == PP_BAD_REQUEST, "malformed request code");
    pp_header frame = request(fd, PP_GET_FRAME, PP_FRAME, 4, params, 1);
    uint8_t info[36];
    require(frame.length >= sizeof info, "frame reply length");
    read_all(fd, info, sizeof info);
    uint32_t id = pp_get32(info), w = pp_get32(info + 4), h = pp_get32(info + 8);
    require(id && w >= 80 && h >= 96 && pp_get32(info + 12) == PP_RGBA8 &&
            pp_get32(info + 16) == 1 && !pp_get32(info + 20) && !pp_get32(info + 24) &&
            pp_get32(info + 28) == w && pp_get32(info + 32) == h &&
            frame.length == 36 + (uint64_t)w * h * 4, "full frame metadata");
    uint8_t *pixels = malloc(frame.length - sizeof info);
    require(pixels != NULL, "allocate frame");
    read_all(fd, pixels, frame.length - sizeof info);
    require(memcmp(pixels + ((size_t)47 * w + 31) * 4, "\x20\x60\xa0", 3) == 0,
            "target pixel in local capture");
    require(memcmp(pixels + ((size_t)47 * w + 31) * 4, pixels, 3) != 0,
            "capture includes background");
    free(pixels);
    puts("PASS local status, malformed request and capture");
    if (strcmp(argv[1], "wait") == 0) {
        params[0] = id;
        params[1] = 100;
        uint8_t change[8];
        require(request(fd, PP_WAIT, PP_CHANGE, 5, params, 2).length == sizeof change,
                "device wait reply length");
        read_all(fd, change, sizeof change);
        require(pp_get32(change) == id && pp_get32(change + 4) == 0, "device wait without change");
        puts("PASS local wait without change");
    } else {
        require(strcmp(argv[1], "status") == 0, "expected status or wait");
    }
    CHECK(close(fd));
    return 0;
}
#else

static void log_input(screen_event_t ev, int type) {
    int xy[2], value, flags;
    switch (type) {
    case SCREEN_EVENT_MTOUCH_TOUCH:
    case SCREEN_EVENT_MTOUCH_MOVE:
    case SCREEN_EVENT_MTOUCH_RELEASE:
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_SOURCE_POSITION, xy));
        printf("%s %d %d\n", type == SCREEN_EVENT_MTOUCH_TOUCH ? "DOWN" :
               type == SCREEN_EVENT_MTOUCH_MOVE ? "MOVE" : "UP", xy[0], xy[1]);
        break;
    case SCREEN_EVENT_POINTER:
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_SOURCE_POSITION, xy));
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_BUTTONS, &value));
        printf("POINTER %d %d %d\n", xy[0], xy[1], value);
        break;
    case SCREEN_EVENT_KEYBOARD:
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_SYM, &value));
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_FLAGS, &flags));
        printf("KEY %d %d\n", value, !!(flags & KEY_DOWN));
        break;
    }
}

int main(int argc, char **argv) {
    screen_context_t ctx;
    screen_window_t win;
    screen_display_t display;
    screen_buffer_t buf;
    screen_event_t ev;
    int size[2], usage = SCREEN_USAGE_NATIVE, fmt = SCREEN_FORMAT_RGBA8888;
    int sensitivity = SCREEN_SENSITIVITY_ALWAYS;
    int visible = 1;
    int extended = argc == 2 && strcmp(argv[1], "extended") == 0;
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
        int type;
        CHECK(screen_get_event(ctx, ev, -1));
        CHECK(screen_get_event_property_iv(ev, SCREEN_PROPERTY_TYPE, &type));
        if (extended || type == SCREEN_EVENT_MTOUCH_TOUCH || type == SCREEN_EVENT_MTOUCH_RELEASE)
            log_input(ev, type);
    }
}
#endif
