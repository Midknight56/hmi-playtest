// SPDX-License-Identifier: Apache-2.0
#include "proto.h"
#include <string.h>

uint32_t pp_get32(const uint8_t *p) {
    return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
           ((uint32_t)p[2] << 8) | p[3];
}

void pp_put32(uint8_t *p, uint32_t v) {
    p[0] = v >> 24;
    p[1] = v >> 16;
    p[2] = v >> 8;
    p[3] = v;
}

static const uint8_t prefix[6] = {'H','M','I','T',0,1};

int pp_encode(uint8_t out[PP_HEADER_SIZE], const pp_header *h) {
    if (h->length > PP_MAX_BODY) return -1;
    memcpy(out, prefix, sizeof prefix);
    out[6] = h->type >> 8;
    out[7] = h->type;
    pp_put32(out + 8, h->length);
    pp_put32(out + 12, h->sequence);
    return 0;
}

int pp_decode(const uint8_t in[PP_HEADER_SIZE], pp_header *h) {
    if (memcmp(in, prefix, sizeof prefix) != 0) return -1;
    h->type = ((uint16_t)in[6] << 8) | in[7];
    h->length = pp_get32(in + 8);
    h->sequence = pp_get32(in + 12);
    return h->length <= PP_MAX_BODY ? 0 : -1;
}
