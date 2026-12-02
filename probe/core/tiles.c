// SPDX-License-Identifier: Apache-2.0
#include "tiles.h"
#include "proto.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>

enum { TILE_SIDE = 32, FRAME_HEADER = 20, TILE_HEADER = 16 };

static uint32_t tile_extent(uint32_t left) {
    return left < TILE_SIDE ? left : TILE_SIDE;
}

static int different(const uint8_t *pixels, const uint8_t *base,
                     size_t stride, size_t row, uint32_t height) {
    for (uint32_t y = 0; y < height; ++y)
        if (memcmp(pixels + y * stride, base + y * stride, row) != 0) return 1;
    return 0;
}

static uint8_t *write_tile(uint8_t *out, const uint8_t *pixels, size_t stride,
                           uint32_t x, uint32_t y, uint32_t width, uint32_t height) {
    pp_put32(out, x);
    pp_put32(out + 4, y);
    pp_put32(out + 8, width);
    pp_put32(out + 12, height);
    out += TILE_HEADER;
    size_t row = (size_t)width * 4;
    for (uint32_t i = 0; i < height; ++i) {
        memcpy(out, pixels + i * stride, row);
        out += row;
    }
    return out;
}

/* With no output buffer this pass just measures the reply. */
static size_t delta(const uint8_t *pixels, const uint8_t *base,
                    uint32_t width, uint32_t height, uint8_t *out, uint32_t *count) {
    size_t stride = (size_t)width * 4;
    size_t length = 0;
    *count = 0;
    for (uint32_t y = 0; y < height; y += TILE_SIDE) {
        uint32_t h = tile_extent(height - y);
        for (uint32_t x = 0; x < width; x += TILE_SIDE) {
            uint32_t w = tile_extent(width - x);
            size_t offset = y * stride + (size_t)x * 4;
            if (!different(pixels + offset, base + offset, stride, (size_t)w * 4, h))
                continue;
            length += TILE_HEADER + (size_t)w * h * 4;
            ++*count;
            if (out) out = write_tile(out, pixels + offset, stride, x, y, w, h);
        }
    }
    return length;
}

int pp_tiles_encode(uint32_t id, uint32_t width, uint32_t height,
                    const uint8_t *pixels, const uint8_t *base,
                    uint8_t **body, uint32_t *length) {
    uint64_t area = (uint64_t)width * height;
    if (!area || area > (PP_MAX_BODY - FRAME_HEADER - TILE_HEADER) / 4u)
        return EOVERFLOW;
    size_t size = FRAME_HEADER;
    uint32_t count = 0;
    if (base && base != pixels) size += delta(pixels, base, width, height, NULL, &count);
    if (!base || size > PP_MAX_BODY) {
        base = NULL;
        size = FRAME_HEADER + TILE_HEADER + (size_t)area * 4;
        count = 1;
    }
    uint8_t *out = malloc(size);
    if (!out) return ENOMEM;
    pp_put32(out, id);
    pp_put32(out + 4, width);
    pp_put32(out + 8, height);
    pp_put32(out + 12, PP_RGBA8);
    pp_put32(out + 16, count);
    if (!base)
        write_tile(out + FRAME_HEADER, pixels, (size_t)width * 4, 0, 0, width, height);
    else if (count)
        delta(pixels, base, width, height, out + FRAME_HEADER, &count);
    *body = out;
    *length = (uint32_t)size;
    return 0;
}
