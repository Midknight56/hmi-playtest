// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>

int pp_facts(uint32_t pid, uint32_t after_cursor, pp_body *out) {
    (void)pid; (void)after_cursor; (void)out;
    return ENOTSUP;
}
