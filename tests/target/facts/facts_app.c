// SPDX-License-Identifier: Apache-2.0
#include <pthread.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <unistd.h>

static sigset_t signals;
static slog2_buffer_t log;

static void *crash_on_signal(void *unused) {
    (void)unused;
    int signal;
    if (sigwait(&signals, &signal) != 0) _Exit(1);
    if (slog2f(log, 9, SLOG2_INFO, "T4 application crash marker") == -1) _Exit(1);
    raise(SIGSEGV);
    _Exit(1);
}

int main(int argc, char **argv) {
    if (argc != 3) return 1;
    sigemptyset(&signals);
    sigaddset(&signals, SIGUSR2);
    if (pthread_sigmask(SIG_BLOCK, &signals, NULL) != 0) return 1;

    slog2_buffer_set_config_t config = {
        .buffer_set_name = "facts.app", .num_buffers = 1,
        .verbosity_level = SLOG2_INFO,
        .buffer_config = {{.buffer_name = "events", .num_pages = 1}},
    };
    if (slog2_register(&config, &log, 0) == -1) return 1;

    size_t size = 8u * 1024u * 1024u;
    volatile unsigned char *memory = mmap(NULL, size, PROT_READ | PROT_WRITE,
                                         MAP_ANON | MAP_PRIVATE, -1, 0);
    if (memory == MAP_FAILED) return 1;
    size_t page_size = (size_t)sysconf(_SC_PAGESIZE);
    for (size_t i = 0; i < size; i += page_size) memory[i] = 1;

    pthread_t thread;
    if (pthread_create(&thread, NULL, crash_on_signal, NULL) != 0) return 1;
    int coid = ConnectAttach(0, atoi(argv[1]), atoi(argv[2]), _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) return 1;
    printf("READY %d\n", getpid());
    fflush(stdout);
    int message = 42;
    return MsgSend(coid, &message, sizeof message, NULL, 0) == -1;
}
