// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>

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
    screen_destroy_context(s->context);
}

int pp_frame(pp_screen *s, uint32_t since, pp_body *out) {
    if (since) return ENOTSUP;
    static uint32_t id;
    int dims[2], stride, usage = SCREEN_USAGE_NATIVE | SCREEN_USAGE_READ;
    /* The capture buffer must expose R,G,B,A in ascending byte addresses. */
    int format = SCREEN_FORMAT_BGRA8888;
    screen_pixmap_t pix;
    screen_buffer_t buf;
    void *pixels;
    if (screen_get_display_property_iv(s->display, SCREEN_PROPERTY_SIZE, dims)) return errno;
    if (dims[0] <= 0 || dims[1] <= 0 ||
        (uint64_t)dims[0] * dims[1] > (PP_MAX_BODY - 36u) / 4u) return EOVERFLOW;
    if (screen_create_pixmap(&pix, s->context)) return errno;
    int error = 0;
    if (screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_USAGE, &usage) ||
        screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_FORMAT, &format) ||
        screen_set_pixmap_property_iv(pix, SCREEN_PROPERTY_BUFFER_SIZE, dims) ||
        screen_create_pixmap_buffer(pix) ||
        screen_get_pixmap_property_pv(pix, SCREEN_PROPERTY_RENDER_BUFFERS, (void **)&buf) ||
        screen_read_display(s->display, buf, 0, NULL, 0) ||
        screen_get_buffer_property_iv(buf, SCREEN_PROPERTY_STRIDE, &stride) ||
        screen_get_buffer_property_pv(buf, SCREEN_PROPERTY_POINTER, &pixels)) error = errno;
    if (!error) {
        size_t row = (size_t)dims[0] * 4;
        size_t length = 36 + row * dims[1];
        if (stride < 0 || (size_t)stride < row) error = EINVAL;
        else if (!(out->data = malloc(length))) error = ENOMEM;
        else {
            if (++id == 0) ++id;
            uint32_t fields[] = {id,dims[0],dims[1],PP_RGBA8,1,0,0,dims[0],dims[1]};
            for (size_t i = 0; i < 9; ++i) pp_put32(out->data + 4*i, fields[i]);
            for (int y = 0; y < dims[1]; ++y)
                memcpy(out->data + 36 + row*y, (uint8_t *)pixels + (size_t)stride*y, row);
            out->length = (uint32_t)length;
        }
    }
    screen_destroy_pixmap(pix);
    return error;
}

int pp_wait(pp_screen *s, uint32_t since, uint32_t timeout_ms, pp_body *out) {
    (void)s; (void)since; (void)timeout_ms; (void)out;
    return ENOTSUP;
}
