// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <arpa/inet.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

static int transfer(int fd, uint8_t *p, size_t size, int writing) {
    while (size) {
        ssize_t n = writing ? send(fd, p, size, 0) : recv(fd, p, size, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        p += n;
        size -= (size_t)n;
    }
    return 0;
}

static int dispatch(pp_screen *s, uint16_t *type, const uint8_t *p, size_t len, pp_body *out) {
    switch (*type) {
    case PP_HELLO: return len == 0 ? 0 : EINVAL;
    case PP_GET_FRAME:
        *type = PP_FRAME;
        return len == 4 ? pp_frame(s, pp_get32(p), out) : EINVAL;
    case PP_INJECT: {
        if (len != 24) return EINVAL;
        pp_action a = {pp_get32(p), pp_get32(p+4), pp_get32(p+8), pp_get32(p+12),
                       pp_get32(p+16), pp_get32(p+20)};
        *type = PP_ACK;
        return pp_inject(s, &a);
    }
    case PP_WAIT:
        *type = PP_CHANGE;
        return len == 8 ? pp_wait(s, pp_get32(p), pp_get32(p+4), out) : EINVAL;
    case PP_FACTS:
        *type = PP_FACTS_REPLY;
        return len == 8 ? pp_facts(pp_get32(p), pp_get32(p+4), out) : EINVAL;
    default: return ENOTSUP;
    }
}

static void serve(int fd, pp_screen *s) {
    struct timeval timeout = {.tv_sec = 30};
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout);
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout);
    for (;;) {
        uint8_t header[PP_HEADER_SIZE], request[24], error_body[128];
        pp_header h;
        if (transfer(fd, header, sizeof header, 0) || pp_decode(header, &h) ||
            h.length > sizeof request || transfer(fd, request, h.length, 0)) return;
        pp_body out = {0};
        int error = dispatch(s, &h.type, request, h.length, &out);
        uint8_t *reply = out.data;
        h.length = out.length;
        if (error) {
            uint32_t code = error == ENOTSUP ? PP_UNSUPPORTED :
                            error == EINVAL ? PP_BAD_REQUEST : PP_TARGET_ERROR;
            pp_put32(error_body, code);
            snprintf((char *)error_body + 4, sizeof error_body - 4, "%s", strerror(error));
            reply = error_body;
            h.type = PP_ERROR;
            h.length = 4 + strlen((char *)reply + 4);
        }
        int failed = pp_encode(header, &h) || transfer(fd, header, sizeof header, 1) ||
                     transfer(fd, reply, h.length, 1);
        free(out.data);
        if (failed) return;
    }
}

int main(void) {
    signal(SIGPIPE, SIG_IGN);
    pp_screen screen;
    int err = pp_screen_open(&screen);
    if (err) { fprintf(stderr, "Open display: %s\n", strerror(err)); return 1; }
    err = pp_resmgr_start(&screen);
    if (err && err != ENOTSUP) { fprintf(stderr, "Register device: %s\n", strerror(err)); return 1; }
    int fd = socket(AF_INET, SOCK_STREAM, 0), reuse = 1;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(8000),
                               .sin_addr.s_addr = htonl(INADDR_ANY)};
    if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof reuse) ||
        bind(fd, (struct sockaddr *)&addr, sizeof addr) || listen(fd, 4)) {
        perror("Open probe socket");
        return 1;
    }
    for (;;) {
        int client = accept(fd, NULL, NULL);
        if (client < 0 && errno == EINTR) continue;
        if (client < 0) { perror("Accept client"); break; }
        serve(client, &screen);
        close(client);
    }
    close(fd);
    pp_screen_close(&screen);
    return 1;
}
