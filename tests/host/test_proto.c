// SPDX-License-Identifier: Apache-2.0
#include "proto.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv) {
    const uint8_t expected[] = {'H','M','I','T',0,1,0,PP_FRAME,0,0,0,40,1,2,3,4};
    uint8_t bytes[PP_HEADER_SIZE];
    pp_header h = {PP_FRAME, 40, 0x01020304}, decoded;
    assert(pp_encode(bytes, &h) == 0);
    assert(memcmp(bytes, expected, sizeof expected) == 0);
    assert(pp_decode(bytes, &decoded) == 0 && decoded.sequence == h.sequence);
    assert(decoded.type == h.type && decoded.length == h.length);
    bytes[0] = 0;
    assert(pp_decode(bytes, &decoded) != 0);
    bytes[0] = 'H';
    bytes[5]++;
    assert(pp_decode(bytes, &decoded) != 0);
    bytes[5]--;
    memset(bytes + 8, 255, 4);
    assert(pp_decode(bytes, &decoded) != 0);
    h.length = PP_MAX_BODY + 1;
    assert(pp_encode(bytes, &h) != 0);
    assert(argc == 2);
    FILE *out = fopen(argv[1], "wb");
    assert(out);
    /* A complete one pixel frame, built using the public word codec. */
    h.length = 40;
    assert(pp_encode(bytes, &h) == 0);
    assert(fwrite(bytes, 1, sizeof bytes, out) == sizeof bytes);
    const uint32_t fields[] = {7,1,1,PP_RGBA8,1,0,0,1,1};
    for (size_t i = 0; i < sizeof fields / sizeof *fields; ++i) {
        pp_put32(bytes, fields[i]);
        assert(pp_get32(bytes) == fields[i]);
        assert(fwrite(bytes, 1, 4, out) == 4);
    }
    assert(fwrite("\x11\x22\x33\xff", 1, 4, out) == 4);
    assert(fclose(out) == 0);
    puts("PASS header, limits and frame fixture");
    return 0;
}
