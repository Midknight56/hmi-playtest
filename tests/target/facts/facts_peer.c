// SPDX-License-Identifier: Apache-2.0
#include <signal.h>
#include <stdio.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <unistd.h>

int main(void) {
    sigset_t signals;
    sigemptyset(&signals);
    sigaddset(&signals, SIGUSR1);
    if (sigprocmask(SIG_BLOCK, &signals, NULL) == -1) return 1;

    slog2_buffer_set_config_t config = {
        .buffer_set_name = "facts.peer", .num_buffers = 1,
        .verbosity_level = SLOG2_INFO,
        .buffer_config = {{.buffer_name = "events", .num_pages = 1}},
    };
    slog2_buffer_t log;
    int channel = ChannelCreate(0);
    if (channel == -1 || slog2_register(&config, &log, 0) == -1) return 1;
    printf("READY %d %d\n", getpid(), channel);
    fflush(stdout);

    int signal;
    if (sigwait(&signals, &signal) != 0) return 1;
    int message;
    if (MsgReceive(channel, &message, sizeof message, NULL) <= 0) return 1;
    if (message != 42) return 1;
    for (unsigned i = 0; i < 2; ++i)
        if (slog2f(log, 8, SLOG2_INFO, "%s", "T4 peer \"ready\" \\ café") == -1)
            return 1;
    puts("RECEIVED");
    fflush(stdout);
    for (;;) pause();
}
