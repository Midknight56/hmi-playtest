// SPDX-License-Identifier: Apache-2.0
#include "../../probe/core/tiles.h"
#include "../../probe/core/proto.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { WIDTH = 35, HEIGHT = 33, ROW = WIDTH * 4, BYTES = ROW * HEIGHT };

static void check_fields(const uint8_t *data, const uint32_t *fields, size_t count) {
    for (size_t i = 0; i < count; ++i)
        assert(pp_get32(data + 4 * i) == fields[i]);
}

int main(void) {
    uint8_t first[BYTES], second[BYTES], reconstructed[BYTES];
    uint8_t *body;
    uint32_t length;
    for (size_t i = 0; i < BYTES; ++i) first[i] = (uint8_t)i;
    memcpy(second, first, BYTES);

    assert(pp_tiles_encode(1, WIDTH, HEIGHT, first, NULL, &body, &length) == 0);
    assert(length == 36 + BYTES);
    check_fields(body, (uint32_t[]){1, WIDTH, HEIGHT, PP_RGBA8, 1, 0, 0, WIDTH, HEIGHT}, 9);
    assert(memcmp(body + 36, first, BYTES) == 0);
    free(body);

    assert(pp_tiles_encode(1, WIDTH, HEIGHT, first, second, &body, &length) == 0);
    assert(length == 20);
    check_fields(body, (uint32_t[]){1, WIDTH, HEIGHT, PP_RGBA8, 0}, 5);
    free(body);

    second[31 * 4 + 2] ^= 0xff;
    second[32 * ROW + 34 * 4 + 3] ^= 0xff;
    assert(pp_tiles_encode(2, WIDTH, HEIGHT, second, first, &body, &length) == 0);
    assert(length == 20 + 16 + 32 * 32 * 4 + 16 + 3 * 4);
    check_fields(body, (uint32_t[]){2, WIDTH, HEIGHT, PP_RGBA8, 2}, 5);
    check_fields(body + 20, (uint32_t[]){0, 0, 32, 32}, 4);
    check_fields(body + 36 + 32 * 32 * 4, (uint32_t[]){32, 32, 3, 1}, 4);
    memcpy(reconstructed, first, BYTES);
    for (size_t y = 0; y < 32; ++y)
        memcpy(reconstructed + y * ROW, body + 36 + y * 32 * 4, 32 * 4);
    memcpy(reconstructed + 32 * ROW + 32 * 4, body + length - 3 * 4, 3 * 4);
    assert(memcmp(reconstructed, second, BYTES) == 0);
    free(body);
    puts("PASS host tiles: full, unchanged, pixel order, clipped edges, reconstruction");
    return 0;
}
