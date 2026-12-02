// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <devctl.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/dcmd_dumper.h>
#include <sys/neutrino.h>
#include <time.h>
#include <unistd.h>

int pp_record_event(int crash, uint32_t pid, char *text);
int pp_event_array(int crash, uint32_t pid, uint32_t after,
                   uint32_t through, pp_body *out);

enum { DUMP_PULSE = _PULSE_CODE_MINAVAIL };
static int dumper_fd = -1, channel = -1;

/* Subscribe before the first facts request so early notices can be queued. */
__attribute__((constructor))
static void subscribe(void) {
    if (dumper_fd >= 0) return;
    int fd = open("/proc/dumper", O_RDONLY | O_CLOEXEC);
    if (fd < 0) return;
    int chid = ChannelCreate(_NTO_CHF_PRIVATE | _NTO_CHF_FIXED_PRIORITY);
    if (chid >= 0) {
        int coid = ConnectAttach(0, 0, chid, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC);
        if (coid >= 0) {
            struct sigevent notification;
            SIGEV_PULSE_INIT(&notification, coid, SIGEV_PULSE_PRIO_INHERIT, DUMP_PULSE, 0);
            SIGEV_MAKE_UPDATEABLE(&notification);
            if (MsgRegisterEvent(&notification, fd) == 0) {
                if (devctl(fd, DCMD_DUMPER_NOTIFYEVENT, &notification,
                           sizeof notification, NULL) == EOK) {
                    dumper_fd = fd;
                    channel = chid;
                    return;
                }
                MsgUnregisterEvent(&notification);
            }
            ConnectDetach(coid);
        }
        ChannelDestroy(chid);
    }
    close(fd);
}

static int record_dump(pid_t pid) {
    dump_info_t request = {.i.pid = pid};
    char path[PATH_MAX] = {0};
    iov_t input, output;
    SETIOV(&input, &request.i, sizeof request.i);
    SETIOV(&output, path, sizeof path);
    int status = devctlv(dumper_fd, DCMD_DUMPER_GETPATH, 1, 1, &input, &output, NULL);
    path[sizeof path - 1] = '\0';
    char notice[PATH_MAX + 32];
    if (status == EOK && path[0])
        snprintf(notice, sizeof notice, "Core dump requested at %s", path);
    else
        strcpy(notice, "Core dump requested");
    char *text = strdup(notice);
    if (!text) return ENOMEM;
    int error = pp_record_event(1, (uint32_t)pid, text);
    if (error) free(text);
    return error;
}

int pp_collect_crashes(void) {
    static pid_t pending;
    subscribe();
    if (dumper_fd < 0) return 0;
    for (;;) {
        if (pending > 0) {
            int error = record_dump(pending);
            if (error) return error;
            pending = 0;
        }
        const uint64_t immediate = 0;
        if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE,
                         NULL, &immediate, NULL) < 0) return errno;
        struct _pulse pulse;
        if (MsgReceivePulse(channel, &pulse, sizeof pulse, NULL) < 0) {
            if (errno == EINTR) continue;
            return errno == ETIMEDOUT ? 0 : errno;
        }
        if (pulse.code == DUMP_PULSE) pending = pulse.value.sival_int;
    }
}

int pp_crashes(uint32_t pid, uint32_t after, uint32_t through, pp_body *out) {
    return pp_event_array(1, pid, after, through, out);
}
