// SPDX-License-Identifier: Apache-2.0
#ifndef PLAYTEST_PROTO_H
#define PLAYTEST_PROTO_H
#include <stdint.h>

/* TCP, one request then one reply. All integers are unsigned big endian.
 * Header: "HMIT", major:u8=0, minor:u8=1, type:u16, length:u32, seq:u32.
 * Length excludes the header. Echo seq on every reply, including errors.
 * Except where noted, each body field below occupies four bytes. */
#define PP_HEADER_SIZE 16
#define PP_MAX_BODY (64u * 1024u * 1024u)
enum pp_type {
    PP_HELLO = 1,      /* empty -> HELLO: empty. Header negotiates exact version. */
    PP_GET_FRAME = 2,  /* since_id (0: full; stale id: full tile) -> FRAME */
    PP_FRAME = 3,      /* id,w,h,format,count; repeated x,y,w,h + w*h*4 bytes */
    PP_INJECT = 4,     /* kind,x,y,contact,value,flags -> ACK. Display pixels. */
    PP_ACK = 5,        /* empty */
    PP_WAIT = 6,       /* since_id,timeout_ms -> CHANGE */
    PP_CHANGE = 7,     /* current_id,changed (0=timeout, 1=changed) */
    PP_FACTS = 8,      /* pid (0=all), after_cursor (0=initial) -> FACTS_REPLY */
    PP_FACTS_REPLY = 9,/* UTF8 JSON object. cursor:u32; arrays:
        processes [{pid,name,memory_bytes}], threads [{pid,tid,state,blocked_on_pid}],
        crashes [{pid,notice}], logs [{pid,line}]. Unknown numeric facts are null.
        Each cursor denotes the last notice/log included; process/thread data is current. */
    PP_ERROR = 10      /* code:u32 followed by UTF8 detail, no terminator */
};
enum pp_format { PP_RGBA8 = 1 }; /* R,G,B,A bytes, packed rows, top left origin */
enum pp_input { PP_DOWN=1, PP_MOVE, PP_UP, PP_POINTER, PP_KEY };
/* Touch uses contact. Pointer value is the button mask. Key value is its symbol,
 * flags bit 0 is pressed. All unused fields are zero. */
enum pp_error { PP_BAD_REQUEST=1, PP_UNSUPPORTED, PP_TARGET_ERROR };
typedef struct { uint16_t type; uint32_t length, sequence; } pp_header;
uint32_t pp_get32(const uint8_t *p);
void pp_put32(uint8_t *p, uint32_t v);
int pp_encode(uint8_t out[PP_HEADER_SIZE], const pp_header *header);
int pp_decode(const uint8_t in[PP_HEADER_SIZE], pp_header *header);
#endif
