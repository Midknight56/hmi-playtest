// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <dlfcn.h>
#include <errno.h>
#include <slog2_parse.h>
#include <stdlib.h>
#include <string.h>

int pp_record_event(int crash, uint32_t pid, char *text);
int pp_event_array(int crash, uint32_t pid, uint32_t after,
                   uint32_t through, pp_body *out);

typedef struct {
    uint64_t timestamp;
    uint32_t pid;
    uint16_t sequence, monotonic;
    char *text;
} packet;

typedef struct {
    packet *items;
    size_t count, capacity;
    int error;
} snapshot;

static snapshot previous;

static int compare_packets(const void *a, const void *b) {
    const packet *x = a, *y = b;
    if (x->timestamp != y->timestamp) return x->timestamp < y->timestamp ? -1 : 1;
    if (x->pid != y->pid) return x->pid < y->pid ? -1 : 1;
    if (x->sequence != y->sequence) return x->sequence < y->sequence ? -1 : 1;
    return (int)x->monotonic - (int)y->monotonic;
}

static int collect_packet(slog2_packet_info_t *info, void *payload, void *context) {
    snapshot *scan = context;
    if (info->data_type != SLOG2_TYPE_ASCII_STRING || !payload) return 0;
    if (scan->count == scan->capacity) {
        if (scan->capacity > SIZE_MAX / sizeof(packet) / 2)
            return scan->error = EOVERFLOW;
        size_t capacity = scan->capacity ? scan->capacity * 2 : 256;
        packet *items = realloc(scan->items, capacity * sizeof *items);
        if (!items) return scan->error = ENOMEM;
        scan->items = items;
        scan->capacity = capacity;
    }
    packet sample = {
        .timestamp = info->timestamp,
        .pid = info->owner_pid,
        .sequence = info->sequence_number,
        .monotonic = info->flags & SLOG2_PACKET_FLAGS_MONOTONIC,
    };
    /* Packet identity stays the same when a buffer becomes an orphan. */
    if (!previous.count || !bsearch(&sample, previous.items, previous.count,
                                    sizeof sample, compare_packets)) {
        sample.text = strndup(payload, info->data_size);
        if (!sample.text) return scan->error = ENOMEM;
    }
    scan->items[scan->count++] = sample;
    return 0;
}

typedef int (*parse_logs)(uint32_t, char *, char *, slog2_packet_info_t *,
                          slog2_packet_callback, void *);

static parse_logs find_parser(void) {
    void *library = dlopen("libslog2parse.so.1", RTLD_NOW | RTLD_LOCAL);
    if (!library) return NULL;
    parse_logs parse = (parse_logs)dlsym(library, "slog2_parse_all");
    if (!parse) dlclose(library);
    return parse;
}

int pp_collect_logs(void) {
    static parse_logs parse;
    if (!parse) parse = find_parser();
    if (!parse) return 0;

    snapshot scan = {0};
    slog2_packet_info_t info = SLOG2_PACKET_INFO_INIT;
    int result = parse(0, NULL, NULL, &info, collect_packet, &scan);
    if (result == 0 && !scan.error) {
        if (scan.count > 1) qsort(scan.items, scan.count, sizeof *scan.items, compare_packets);
        for (size_t i = 0; i < scan.count; ++i) {
            packet *entry = &scan.items[i];
            if (entry->text && (!i || compare_packets(entry - 1, entry))) {
                scan.error = pp_record_event(0, entry->pid, entry->text);
                if (scan.error) break;
                entry->text = NULL;
            }
        }
    }
    for (size_t i = 0; i < scan.count; ++i) {
        free(scan.items[i].text);
        scan.items[i].text = NULL;
    }
    if (result == 0 && !scan.error) {
        free(previous.items);
        previous = scan;
    } else {
        free(scan.items);
    }
    return scan.error;
}

int pp_logs(uint32_t pid, uint32_t after, uint32_t through, pp_body *out) {
    return pp_event_array(0, pid, after, through, out);
}
