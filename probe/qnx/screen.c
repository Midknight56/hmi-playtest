// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include "../core/tiles.h"
#include <errno.h>
#include <pthread.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

struct frame {
    uint8_t *pixels;
    uint32_t id;
    int width, height;
};

/* The service opens one display. Keep the two most recent distinct captures. */
static struct {
    screen_pixmap_t pixmap;
    screen_buffer_t buffer;
    int width, height;
    struct frame current, previous;
} capture;
static pthread_mutex_t capture_lock = PTHREAD_MUTEX_INITIALIZER;

int pp_screen_open(pp_screen *s) {
    int flags = SCREEN_DISPLAY_MANAGER_CONTEXT | SCREEN_INPUT_PROVIDER_CONTEXT;
    if (screen_create_context(&s->context, flags)) return errno;
    int count = 0;
    int error = 0;
    if (screen_get_context_property_iv(s->context, SCREEN_PROPERTY_DISPLAY_COUNT, &count))
        error = errno;
    else if (count < 1) error = ENODEV;
    else {
        screen_display_t *displays = calloc((size_t)count, sizeof *displays);
        if (!displays) error = ENOMEM;
        else if (screen_get_context_property_pv(s->context, SCREEN_PROPERTY_DISPLAYS,
                                               (void **)displays)) error = errno;
        else s->display = displays[0];
        free(displays);
    }
    if (error) pp_screen_close(s);
    return error;
}

void pp_screen_close(pp_screen *s) {
    pthread_mutex_lock(&capture_lock);
    if (capture.pixmap) screen_destroy_pixmap(capture.pixmap);
    free(capture.current.pixels);
    free(capture.previous.pixels);
    memset(&capture, 0, sizeof capture);
    pthread_mutex_unlock(&capture_lock);
    screen_destroy_context(s->context);
}

static int prepare_capture(pp_screen *s, int dims[2]) {
    if (capture.pixmap && capture.width == dims[0] && capture.height == dims[1])
        return 0;
    int usage = SCREEN_USAGE_NATIVE | SCREEN_USAGE_READ;
    /* The capture buffer must expose R,G,B,A in ascending byte addresses. */
    int format = SCREEN_FORMAT_BGRA8888;
    screen_pixmap_t pix;
    screen_buffer_t buf;
    if (screen_create_pixmap(&pix, s->context)) return errno;
    if (screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_USAGE, &usage) ||
        screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_FORMAT, &format) ||
        screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_BUFFER_SIZE, dims) ||
        screen_create_pixmap_buffer(pix) ||
        screen_get_pixmap_property_pv(pix, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buf)) {
        int error = errno;
        screen_destroy_pixmap(pix);
        return error;
    }
    if (capture.pixmap) screen_destroy_pixmap(capture.pixmap);
    capture.pixmap = pix;
    capture.buffer = buf;
    capture.width = dims[0];
    capture.height = dims[1];
    return 0;
}

static int sample_display(pp_screen *s) {
    int dims[2], stride;
    void *pointer;
    if (screen_get_display_property_iv(s->display, SCREEN_PROPERTY_SIZE, dims)) return errno;
    if (dims[0] <= 0 || dims[1] <= 0 ||
        (uint64_t)dims[0] * dims[1] > (PP_MAX_BODY - 36u) / 4u) return EOVERFLOW;
    int error = prepare_capture(s, dims);
    if (error) return error;
    if (screen_read_display(s->display, capture.buffer, 0, NULL, 0) ||
        screen_get_buffer_property_iv(capture.buffer, SCREEN_PROPERTY_STRIDE, &stride) ||
        screen_get_buffer_property_pv(capture.buffer, SCREEN_PROPERTY_POINTER, &pointer))
        return errno;

    size_t row = (size_t)dims[0] * 4;
    if (!pointer || stride < 0 || (size_t)stride < row) return EIO;
    const uint8_t *pixels = pointer;
    if (capture.current.width == dims[0] && capture.current.height == dims[1]) {
        int y = 0;
        while (y < dims[1] &&
               memcmp(capture.current.pixels + row * y, pixels + (size_t)stride * y, row) == 0)
            ++y;
        if (y == dims[1]) return 0;
    }

    uint8_t *packed = capture.previous.pixels;
    if (capture.previous.width != dims[0] || capture.previous.height != dims[1]) {
        packed = malloc(row * dims[1]);
        if (!packed) return ENOMEM;
        free(capture.previous.pixels);
    }
    for (int y = 0; y < dims[1]; ++y)
        memcpy(packed + row * y, pixels + (size_t)stride * y, row);
    uint32_t id = capture.current.id + 1;
    if (!id) id = 1;
    capture.previous = capture.current;
    capture.current = (struct frame){packed, id, dims[0], dims[1]};
    return 0;
}

int pp_frame(pp_screen *s, uint32_t since, pp_body *out) {
    pthread_mutex_lock(&capture_lock);
    int error = sample_display(s);
    if (!error) {
        const struct frame *current = &capture.current;
        const struct frame *previous = &capture.previous;
        const uint8_t *base = NULL;
        if (since == current->id) base = current->pixels;
        else if (since == previous->id && previous->width == current->width &&
                 previous->height == current->height)
            base = previous->pixels;
        error = pp_tiles_encode(current->id, current->width, current->height, current->pixels,
                                base, &out->data, &out->length);
    }
    pthread_mutex_unlock(&capture_lock);
    return error;
}

static uint64_t to_ns(struct timespec time) {
    return (uint64_t)time.tv_sec * 1000000000u + time.tv_nsec;
}

int pp_wait(pp_screen *s, uint32_t since, uint32_t timeout_ms, pp_body *out) {
    struct timespec time;
    if (clock_gettime(CLOCK_MONOTONIC, &time)) return errno;
    uint64_t deadline = to_ns(time) + (uint64_t)timeout_ms * 1000000u;
    uint32_t id;
    for (;;) {
        pthread_mutex_lock(&capture_lock);
        int error = sample_display(s);
        id = capture.current.id;
        pthread_mutex_unlock(&capture_lock);
        if (error) return error;
        if (id != since || !timeout_ms) break;

        if (clock_gettime(CLOCK_MONOTONIC, &time)) return errno;
        uint64_t now = to_ns(time);
        if (now >= deadline) break;
        uint64_t next = now + 25000000u;
        if (next > deadline) next = deadline;
        time = (struct timespec){next / 1000000000u, next % 1000000000u};
        error = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &time, NULL);
        if (error && error != EINTR) return error;
    }
    uint8_t *body = malloc(8);
    if (!body) return ENOMEM;
    pp_put32(body, id);
    pp_put32(body + 4, id != since);
    *out = (pp_body){body, 8};
    return 0;
}
