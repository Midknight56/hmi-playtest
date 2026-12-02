// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>

int pp_crashes(uint32_t pid, uint32_t after, uint32_t through, pp_body *out) {
    (void)pid; (void)after; (void)through; (void)out;
    return ENOTSUP;
}
