// SPDX-License-Identifier: Apache-2.0
#include <errno.h>
#include <stdio.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/procmgr.h>
#include <sys/types.h>
#include <unistd.h>


static int drop_error(const char *step, int error) {
    fprintf(stderr, "Drop probe privileges (%s): %s\n", step, strerror(error));
    return 1;
}

int pp_drop_privileges(uid_t uid, gid_t gid) {
    const unsigned allow = PROCMGR_ADN_NONROOT | PROCMGR_AOP_ALLOW | PROCMGR_AOP_LOCK;
    const unsigned deny = PROCMGR_ADN_NONROOT | PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;

    /* PROCMGR_AID_XPROCESS_QUERY: read process facts for apps owned by other users.
     * PROCMGR_AID_PROT_EXEC: load the log reader shared library on the first facts request.
     * PROCMGR_AID_MAP_FIXED: map the log reader shared library at its selected addresses.
     * Screen input and capture use the context opened at startup. Crash notices use
     * the existing dumper subscription. The probe does not start or signal apps. */
    int error = procmgr_ability(0,
        allow | PROCMGR_AID_XPROCESS_QUERY,
        allow | PROCMGR_AID_PROT_EXEC,
        allow | PROCMGR_AID_MAP_FIXED,
        deny | PROCMGR_AID_EOL);
    if (error) return drop_error("lock abilities", error);

    if (setgroups(0, NULL)) return drop_error("setgroups", errno);
    if (setgid(gid)) return drop_error("setgid", errno);
    if (setuid(uid)) return drop_error("setuid", errno);

    struct _client_info self;
    if (ConnectClientInfo(-1, &self, 0) < 0) return drop_error("read credentials", errno);
    const struct _cred_info *cred = &self.cred;
    if (!uid || !gid || cred->ruid != uid || cred->euid != uid || cred->suid != uid ||
        cred->rgid != gid || cred->egid != gid || cred->sgid != gid)
        return drop_error("verify credentials", EPERM);
    /* No supplementary groups (the list may repeat the primary group). */
    gid_t groups[8];
    int count = getgroups(8, groups);
    if (count < 0) return drop_error("read groups", errno);
    for (int i = 0; i < count; ++i)
        if (groups[i] != gid) return drop_error("verify groups", EPERM);
    return 0;
}
