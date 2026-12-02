// SPDX-License-Identifier: Apache-2.0
#ifndef PLAYTEST_TILES_H
#define PLAYTEST_TILES_H
#include <stdint.h>

/* Images use packed RGBA rows of the same size. A null base requests a full image.
 * On success the caller owns the allocated body. */
int pp_tiles_encode(uint32_t id, uint32_t width, uint32_t height,
                    const uint8_t *pixels, const uint8_t *base,
                    uint8_t **body, uint32_t *length);
#endif
