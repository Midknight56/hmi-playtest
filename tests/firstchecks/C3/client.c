#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/dispatch.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <unistd.h>

static void *sleep_thread(void *unused)
{
    (void)unused;
    for (unsigned remaining = 60; remaining != 0;)
        remaining = sleep(remaining);
    return NULL;
}

int main(void)
{
    pthread_t sleeper;
    int rc = pthread_create(&sleeper, NULL, sleep_thread, NULL);
    if (rc != 0) {
        fprintf(stderr, "pthread_create: %s\n", strerror(rc));
        return 1;
    }

    int connection = name_open("c3_wait_target", 0);
    if (connection == -1) {
        perror("name_open");
        return 1;
    }
    uint16_t message = _IO_MAX + 1;
    rc = MsgSend(connection, &message, sizeof(message), NULL, 0);
    if (rc == -1)
        perror("MsgSend");
    name_close(connection);
    return rc == -1;
}
