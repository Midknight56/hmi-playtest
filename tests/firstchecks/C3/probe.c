#include <devctl.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/procfs.h>
#include <sys/states.h>
#include <unistd.h>

static const char *state_name(unsigned state)
{
#define STATE_NAME(name) [STATE_##name] = "STATE_" #name
    static const char *const names[] = {
        STATE_NAME(DEAD), STATE_NAME(RUNNING), STATE_NAME(READY),
        STATE_NAME(STOPPED), STATE_NAME(SEND), STATE_NAME(RECEIVE),
        STATE_NAME(REPLY), STATE_NAME(MQ_SEND), STATE_NAME(MQ_RECEIVE),
        STATE_NAME(WAITPAGE), STATE_NAME(SIGSUSPEND), STATE_NAME(SIGWAITINFO),
        STATE_NAME(NANOSLEEP), STATE_NAME(MUTEX), STATE_NAME(CONDVAR),
        STATE_NAME(JOIN), STATE_NAME(INTR), STATE_NAME(SEM), STATE_NAME(WAITCTX),
        STATE_NAME(RWLOCK_READ), STATE_NAME(RWLOCK_WRITE), STATE_NAME(BARRIER),
        STATE_NAME(PIPE), STATE_NAME(MUON_MUTEX), STATE_NAME(TRACEBUFFER),
        STATE_NAME(INTR_ATTACH_EV), STATE_NAME(TIMER_DELEGATE),
        STATE_NAME(SEND_NOTIFY),
    };
#undef STATE_NAME
    if (state < sizeof(names) / sizeof(names[0]) && names[state] != NULL)
        return names[state];
    return "STATE_UNKNOWN";
}

static void print_thread(const procfs_status *thread)
{
    printf("pid=%d tid=%u state=%s", thread->pid, (unsigned)thread->tid,
           state_name(thread->state));
    switch (thread->state) {
    case STATE_SEND:
    case STATE_REPLY:
        printf(" nd=%u coid=%d chid=%d scoid=%d flags=0x%x blocker_pid=%d",
               thread->blocked.connect.nd, thread->blocked.connect.coid,
               thread->blocked.connect.chid, thread->blocked.connect.scoid,
               thread->blocked.connect.flags, thread->blocked.connect.pid);
        break;
    case STATE_RECEIVE:
        printf(" chid=%d", thread->blocked.channel.chid);
        break;
    default:
        break;
    }
    putchar('\n');
}

static int read_threads(int fd)
{
    procfs_info process = {0};
    int rc = devctl(fd, DCMD_PROC_INFO, &process, sizeof(process), NULL);
    if (rc != EOK) {
        fprintf(stderr, "DCMD_PROC_INFO: %s (%d)\n", strerror(rc), rc);
        return 1;
    }
    printf("process pid=%d\n", process.pid);

    pthread_t next_tid = 1;
    for (;;) {
        procfs_status thread = {.tid = next_tid};
        rc = devctl(fd, DCMD_PROC_TIDSTATUS, &thread, sizeof(thread), NULL);
        if (rc == ESRCH)
            return 0;
        if (rc != EOK) {
            fprintf(stderr, "DCMD_PROC_TIDSTATUS: %s (%d)\n", strerror(rc), rc);
            return 1;
        }
        print_thread(&thread);
        next_tid = thread.tid + 1;
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) {
        fprintf(stderr, "usage: %s pid\n", argv[0]);
        return 2;
    }
    char *end;
    errno = 0;
    long pid = strtol(argv[1], &end, 10);
    if (errno != 0 || *end != '\0' || pid < 1 || pid > INT_MAX) {
        fprintf(stderr, "invalid pid: %s\n", argv[1]);
        return 2;
    }
    char path[64];
    snprintf(path, sizeof(path), "/proc/%ld/ctl", pid);
    int fd = open(path, O_RDONLY);
    if (fd == -1) {
        int error = errno;
        fprintf(stderr, "open %s: %s (%d)\n", path, strerror(error), error);
        return 1;
    }
    int result = read_threads(fd);
    close(fd);
    return result;
}
