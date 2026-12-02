#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/dispatch.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <unistd.h>

int main(void)
{
    name_attach_t *server = name_attach(NULL, "c3_wait_target", 0);
    if (server == NULL) {
        perror("name_attach");
        return 1;
    }

    puts("ready");
    fflush(stdout);
    int result = 0;
    for (;;) {
        union {
            struct _pulse pulse;
            uint16_t type;
        } message;
        int received = MsgReceive(server->chid, &message, sizeof(message), NULL);
        if (received == -1) {
            if (errno == EINTR)
                continue;
            perror("MsgReceive");
            result = 1;
            break;
        }
        if (received == 0) {
            if (message.pulse.code == _PULSE_CODE_DISCONNECT)
                ConnectDetach(message.pulse.scoid);
            continue;
        }
        if (message.type == _IO_CONNECT) {
            MsgReply(received, EOK, NULL, 0);
            continue;
        }

        puts("received");
        fflush(stdout);
        for (unsigned remaining = 60; remaining != 0;)
            remaining = sleep(remaining);
        break;
    }
    name_detach(server, 0);
    return result;
}
