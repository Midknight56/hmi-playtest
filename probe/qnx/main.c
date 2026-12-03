// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <arpa/inet.h>
#include <errno.h>
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/types.h>
#include <unistd.h>

int pp_drop_privileges(uid_t uid, gid_t gid);

static uintmax_t parse_id(const char *text, uintmax_t limit) {
    if (!*text || text[strspn(text, "0123456789")]) return 0;
    errno = 0;
    uintmax_t id = strtoumax(text, NULL, 10);
    return errno || id >= limit ? 0 : id;
}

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

int main(int argc, char **argv) {
    /* The system logger's own ordinary account (slogger2 -U 21:21 on the quick start image):
     * log buffers are owned by it and readable by no group, so the probe reads app logs as it. */
    uid_t uid = 21;
    gid_t gid = 21;
    /* The host reaches the probe through the relay (pprelay) and /dev/playprobe.
     * --socket keeps the older direct TCP port 8000 for comparison runs. */
    int use_socket = 0;
    if (argc > 1 && strcmp(argv[argc - 1], "--socket") == 0) {
        use_socket = 1;
        --argc;
    }
    int as_root = argc == 2 && strcmp(argv[1], "--as-root") == 0;
    if (!as_root) {
        for (int i = 1; i < argc; i += 2) {
            if (i + 1 < argc && strcmp(argv[i], "--uid") == 0) {
                uid = (uid_t)parse_id(argv[i + 1], (uid_t)-1);
                if (uid) continue;
            } else if (i + 1 < argc && strcmp(argv[i], "--gid") == 0) {
                gid = (gid_t)parse_id(argv[i + 1], (gid_t)-1);
                if (gid) continue;
            }
            fprintf(stderr, "Usage: %s [--uid ID] [--gid ID] [--socket] or %s --as-root [--socket]\n",
                    argv[0], argv[0]);
            return 1;
        }
    }

    signal(SIGPIPE, SIG_IGN);
    pp_screen screen;
    int err = pp_screen_open(&screen);
    if (err) { fprintf(stderr, "Open display: %s\n", strerror(err)); return 1; }
    err = pp_resmgr_start(&screen);
    if (err && err != ENOTSUP) { fprintf(stderr, "Register device: %s\n", strerror(err)); return 1; }
    if (!use_socket) {
        if (err) { fprintf(stderr, "Register device: %s\n", strerror(err)); return 1; }
        /* The dumper subscription is opened by its constructor before main. */
        if (!as_root && pp_drop_privileges(uid, gid)) return 1;
        fprintf(stderr, "Serving /dev/playprobe only\n");
        for (;;) pause();
    }
    int fd = socket(AF_INET, SOCK_STREAM, 0), reuse = 1;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(8000),
                               .sin_addr.s_addr = htonl(INADDR_ANY)};
    if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof reuse) ||
        bind(fd, (struct sockaddr *)&addr, sizeof addr) || listen(fd, 4)) {
        perror("Open probe socket");
        return 1;
    }
    /* The dumper subscription is opened by its constructor before main. */
    if (!as_root && pp_drop_privileges(uid, gid)) return 1;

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
