// SPDX-License-Identifier: Apache-2.0
#define _POSIX_C_SOURCE 200809L
#include <limits.h>
#include <stdlib.h>
#include <sys/neutrino.h>
#include <unistd.h>

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    char *end;
    long fd = strtol(argv[1], &end, 10);
    if (end == argv[1] || *end || fd < 0 || fd > INT_MAX) return 2;

    int channel = ChannelCreate(0);
    if (channel == -1 || write((int)fd, &channel, sizeof channel) != sizeof channel) return 1;
    close((int)fd);

    struct _pulse request;
    if (MsgReceive(channel, &request, sizeof request, NULL) == -1) return 1;
    for (;;) pause();
}
