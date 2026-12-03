// SPDX-License-Identifier: Apache-2.0
/* The host's door to the probe. Listens on TCP port 8000 and passes each request
 * through the probe's resource manager at /dev/playprobe: one write per request,
 * then reads until the whole reply is in. The probe itself opens no network port.
 * Starts as root to open the device and the port, then runs as an ordinary user
 * with every ability denied and locked. */
#include "../core/proto.h"
#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <inttypes.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/procmgr.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>

enum { MAX_REQUEST = 24 };

static int transfer(int fd, uint8_t *p, size_t size, int writing, int sock) {
    while (size) {
        ssize_t n = sock ? (writing ? send(fd, p, size, 0) : recv(fd, p, size, 0))
                         : (writing ? write(fd, p, size) : read(fd, p, size));
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return -1;
        p += n;
        size -= (size_t)n;
    }
    return 0;
}

/* One request from the host, one reply from the device. Returns 0 to keep serving. */
static int relay_one(int client, int device, unsigned long *served) {
    uint8_t request[PP_HEADER_SIZE + MAX_REQUEST], header[PP_HEADER_SIZE];
    pp_header h;
    if (transfer(client, request, PP_HEADER_SIZE, 0, 1) || pp_decode(request, &h) ||
        h.length > MAX_REQUEST || transfer(client, request + PP_HEADER_SIZE, h.length, 0, 1))
        return -1;
    ssize_t wrote;
    do {
        wrote = write(device, request, PP_HEADER_SIZE + h.length);
    } while (wrote < 0 && errno == EINTR);
    if (wrote != (ssize_t)(PP_HEADER_SIZE + h.length)) {
        perror("pprelay: write /dev/playprobe");
        return -1;
    }
    /* Always drain the whole reply, even if the host has gone, so the device
     * is ready for the next request. */
    if (transfer(device, header, sizeof header, 0, 0) || pp_decode(header, &h) ||
        h.length > PP_MAX_BODY) {
        perror("pprelay: read /dev/playprobe");
        exit(1);
    }
    uint8_t *body = h.length ? malloc(h.length) : NULL;
    if (h.length && !body) exit(1);
    if (transfer(device, body, h.length, 0, 0)) {
        perror("pprelay: read /dev/playprobe body");
        exit(1);
    }
    int failed = transfer(client, header, sizeof header, 1, 1) ||
                 transfer(client, body, h.length, 1, 1);
    free(body);
    if (!failed) ++*served;
    return failed;
}

static int drop(uid_t uid, gid_t gid) {
    const unsigned deny = PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;
    int error = procmgr_ability(0, deny | PROCMGR_AID_EOL);
    if (error) { fprintf(stderr, "pprelay: lock abilities: %s\n", strerror(error)); return 1; }
    if (setgroups(0, NULL) || setgid(gid) || setuid(uid)) {
        perror("pprelay: drop to an ordinary user");
        return 1;
    }
    if (getuid() != uid || geteuid() != uid || getgid() != gid || getegid() != gid) {
        fprintf(stderr, "pprelay: credentials did not change\n");
        return 1;
    }
    return 0;
}

int main(int argc, char **argv) {
    /* Same ordinary account as the probe (the system logger's, 21:21 on the image). */
    uid_t uid = 21;
    gid_t gid = 21;
    if (argc != 1) {
        fprintf(stderr, "Usage: %s\n", argv[0]);
        return 1;
    }
    signal(SIGPIPE, SIG_IGN);
    int device = open("/dev/playprobe", O_RDWR | O_CLOEXEC);
    if (device < 0) { perror("pprelay: open /dev/playprobe"); return 1; }
    int fd = socket(AF_INET, SOCK_STREAM, 0), reuse = 1;
    struct sockaddr_in addr = {.sin_family = AF_INET, .sin_port = htons(8000),
                               .sin_addr.s_addr = htonl(INADDR_ANY)};
    if (fd < 0 || setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &reuse, sizeof reuse) ||
        bind(fd, (struct sockaddr *)&addr, sizeof addr) || listen(fd, 4)) {
        perror("pprelay: open port 8000");
        return 1;
    }
    if (drop(uid, gid)) return 1;
    fprintf(stderr, "pprelay: serving port 8000 through /dev/playprobe as user %u\n", (unsigned)uid);
    unsigned long served = 0;
    for (;;) {
        int client = accept(fd, NULL, NULL);
        if (client < 0 && errno == EINTR) continue;
        if (client < 0) { perror("pprelay: accept"); break; }
        struct timeval timeout = {.tv_sec = 30};
        setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout);
        setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout);
        while (!relay_one(client, device, &served)) {
        }
        close(client);
        fprintf(stderr, "pprelay: %lu requests passed through /dev/playprobe\n", served);
    }
    return 1;
}
