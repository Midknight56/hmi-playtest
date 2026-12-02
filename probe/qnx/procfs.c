// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <devctl.h>
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <limits.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/procfs.h>
#include <sys/states.h>
#include <unistd.h>

int pp_collect_crashes(void);
int pp_collect_logs(void);

typedef struct {
    pp_body body;
    size_t capacity;
    int error;
} json;

static void write_bytes(json *out, const void *data, size_t length) {
    if (out->error) return;
    if (length > PP_MAX_BODY - out->body.length) {
        out->error = EOVERFLOW;
        return;
    }
    size_t need = out->body.length + length;
    if (need > out->capacity) {
        size_t capacity = out->capacity ? out->capacity : 256;
        while (capacity < need) capacity *= 2;
        uint8_t *buffer = realloc(out->body.data, capacity);
        if (!buffer) {
            out->error = ENOMEM;
            return;
        }
        out->capacity = capacity;
        out->body.data = buffer;
    }
    memcpy(out->body.data + out->body.length, data, length);
    out->body.length = (uint32_t)need;
}

static void write_text(json *out, const char *text) {
    write_bytes(out, text, strlen(text));
}

static void write_format(json *out, const char *format, ...) {
    char buffer[128];
    va_list ap;
    va_start(ap, format);
    int length = vsnprintf(buffer, sizeof buffer, format, ap);
    va_end(ap);
    if (length < 0 || (size_t)length >= sizeof buffer) out->error = EOVERFLOW;
    else write_bytes(out, buffer, (size_t)length);
}

static size_t utf8_width(const unsigned char *p) {
    unsigned first = p[0];
    if (first < 0x80) return 1;
    if (first < 0xc2 || first > 0xf4) return 0;
    size_t width = first < 0xe0 ? 2 : first < 0xf0 ? 3 : 4;
    for (size_t i = 1; i < width; ++i)
        if (p[i] < 0x80 || p[i] > 0xbf) return 0;
    if ((first == 0xe0 && p[1] < 0xa0) || (first == 0xed && p[1] >= 0xa0) ||
        (first == 0xf0 && p[1] < 0x90) || (first == 0xf4 && p[1] >= 0x90))
        return 0;
    return width;
}

static void write_string(json *out, const char *text) {
    write_text(out, "\"");
    for (const unsigned char *p = (const unsigned char *)text; *p && !out->error;) {
        if (*p == '"' || *p == '\\') {
            write_text(out, "\\");
            write_bytes(out, p++, 1);
        } else if (*p < 0x20) {
            write_format(out, "\\u%04x", (unsigned)*p++);
        } else {
            size_t width = utf8_width(p);
            if (width) {
                write_bytes(out, p, width);
                p += width;
            } else {
                write_text(out, "\\ufffd");
                ++p;
            }
        }
    }
    write_text(out, "\"");
}

static int finish_json(json *value, pp_body *out) {
    if (value->error) free(value->body.data);
    else *out = value->body;
    return value->error;
}

enum { MAX_EVENTS = 4096, MAX_EVENT_BYTES = 4 * 1024 * 1024 };
typedef struct {
    char *text;
    size_t size;
    uint32_t pid;
    int crash;
} event;

/* Event collection, replay and the reply cursor share this lock. */
static pthread_mutex_t event_lock = PTHREAD_MUTEX_INITIALIZER;
static event events[MAX_EVENTS];
static uint32_t latest_cursor;
static size_t event_count, event_bytes;

/* The caller keeps text on error. On success the event history owns it. */
int pp_record_event(int crash, uint32_t pid, char *text) {
    size_t size = strlen(text) + 1;
    if (latest_cursor == UINT32_MAX || size > MAX_EVENT_BYTES) return EOVERFLOW;
    while (event_count == MAX_EVENTS || event_bytes + size > MAX_EVENT_BYTES) {
        event *oldest = &events[(latest_cursor - event_count) % MAX_EVENTS];
        event_bytes -= oldest->size;
        free(oldest->text);
        --event_count;
    }
    events[latest_cursor % MAX_EVENTS] = (event){text, size, pid, crash};
    ++latest_cursor;
    ++event_count;
    event_bytes += size;
    return 0;
}

static uint64_t first_after(uint32_t after) {
    uint32_t evicted_through = latest_cursor - (uint32_t)event_count;
    return (uint64_t)(after > evicted_through ? after : evicted_through) + 1;
}

static int matches_pid(const event *entry, uint32_t pid) {
    return pid == 0 || entry->pid == pid;
}

int pp_event_array(int crash, uint32_t pid, uint32_t after,
                   uint32_t through, pp_body *out) {
    json value = {0};
    write_text(&value, "[");
    for (uint64_t cursor = first_after(after);
         cursor <= through && cursor <= latest_cursor && !value.error; ++cursor) {
        const event *entry = &events[(cursor - 1) % MAX_EVENTS];
        if (entry->crash != crash || !matches_pid(entry, pid)) continue;
        if (value.body.length > 1) write_text(&value, ",");
        write_text(&value, "{\"pid\":");
        if (entry->pid) write_format(&value, "%" PRIu32, entry->pid);
        else write_text(&value, "null");
        write_text(&value, crash ? ",\"notice\":" : ",\"line\":");
        write_string(&value, entry->text);
        write_text(&value, "}");
    }
    write_text(&value, "]");
    return finish_json(&value, out);
}

static uint32_t last_matching_cursor(uint32_t pid, uint32_t after) {
    uint64_t first = first_after(after);
    for (uint64_t cursor = latest_cursor; cursor >= first; --cursor)
        if (matches_pid(&events[(cursor - 1) % MAX_EVENTS], pid)) return (uint32_t)cursor;
    return after;
}

static const char *thread_state(unsigned state) {
#define NAME(name) [STATE_##name] = "STATE_" #name
    static const char *const names[] = {
        NAME(DEAD), NAME(RUNNING), NAME(READY), NAME(STOPPED), NAME(SEND),
        NAME(RECEIVE), NAME(REPLY), NAME(MQ_SEND), NAME(MQ_RECEIVE), NAME(WAITPAGE),
        NAME(SIGSUSPEND), NAME(SIGWAITINFO), NAME(NANOSLEEP), NAME(MUTEX),
        NAME(CONDVAR), NAME(JOIN), NAME(INTR), NAME(SEM), NAME(WAITCTX),
        NAME(RWLOCK_READ), NAME(RWLOCK_WRITE), NAME(BARRIER), NAME(PIPE),
        NAME(MUON_MUTEX), NAME(TRACEBUFFER), NAME(INTR_ATTACH_EV), NAME(TIMER_DELEGATE),
        NAME(SEND_NOTIFY),
    };
#undef NAME
    return state < sizeof names / sizeof *names && names[state] ?
           names[state] : "STATE_UNKNOWN";
}

static void write_threads(json *threads, int fd, uint32_t pid) {
    for (pthread_t next = 1; !threads->error;) {
        procfs_status thread = {.tid = next};
        if (devctl(fd, DCMD_PROC_TIDSTATUS, &thread, sizeof thread, NULL) != EOK ||
            thread.tid < next) break;
        if (threads->body.length > 1) write_text(threads, ",");
        write_format(threads, "{\"pid\":%" PRIu32 ",\"tid\":%" PRIu32
                     ",\"state\":\"%s\",\"blocked_on_pid\":",
                     pid, (uint32_t)thread.tid, thread_state(thread.state));
        if ((thread.state == STATE_SEND || thread.state == STATE_REPLY) &&
            thread.blocked.connect.pid > 0 && thread.blocked.connect.nd == 0)
            write_format(threads, "%d", thread.blocked.connect.pid);
        else write_text(threads, "null");
        write_text(threads, "}");
        if (thread.tid == INT_MAX) break;
        next = thread.tid + 1;
    }
}

/* Sum the sizes of the process's virtual memory mappings in bytes. */
static int mapped_bytes(int fd, uint64_t *total) {
    int count = 0;
    for (unsigned attempt = 0; attempt != 3; ++attempt) {
        if (devctl(fd, DCMD_PROC_MAPINFO, NULL, 0, &count) != EOK || count < 0)
            return 0;
        if (!count) {
            *total = 0;
            return 1;
        }
        if ((size_t)count > SIZE_MAX / sizeof(procfs_mapinfo)) return 0;
        size_t size = (size_t)count * sizeof(procfs_mapinfo);
        procfs_mapinfo *maps = malloc(size);
        if (!maps) return 0;
        int actual = 0;
        int error = devctl(fd, DCMD_PROC_MAPINFO, maps, size, &actual);
        if (error == EOK && actual >= 0 && actual <= count) {
            uint64_t sum = 0;
            int i = 0;
            for (; i < actual && maps[i].size <= UINT64_MAX - sum; ++i)
                sum += maps[i].size;
            free(maps);
            *total = sum;
            return i == actual;
        }
        free(maps);
        if (error != EOK && error != E2BIG && error != ENOSPC) return 0;
    }
    return 0;
}

static void write_process(json *processes, json *threads, uint32_t pid) {
    if (pid > INT_MAX) return;
    char path[64];
    snprintf(path, sizeof path, "/proc/%" PRIu32 "/ctl", pid);
    int fd = open(path, O_RDONLY | O_CLOEXEC);
    if (fd < 0 && errno != EACCES && errno != EPERM) return;
    if (fd >= 0) {
        procfs_info process;
        int error = devctl(fd, DCMD_PROC_INFO, &process, sizeof process, NULL);
        if (error != EOK && error != EACCES && error != EPERM) {
            close(fd);
            return;
        }
    }
    struct {
        procfs_debuginfo info;
        char path[PATH_MAX];
    } name = {0};
    if (fd >= 0 && devctl(fd, DCMD_PROC_MAPDEBUG_BASE, &name, sizeof name, NULL) != EOK)
        name.info.path[0] = '\0';
    name.path[sizeof name.path - 1] = '\0';
    const char *base = strrchr(name.info.path, '/');
    uint64_t memory;
    if (processes->body.length > 1) write_text(processes, ",");
    write_format(processes, "{\"pid\":%" PRIu32 ",\"name\":", pid);
    write_string(processes, base ? base + 1 : name.info.path);
    write_text(processes, ",\"memory_bytes\":");
    if (fd >= 0 && mapped_bytes(fd, &memory))
        write_format(processes, "%" PRIu64, memory);
    else write_text(processes, "null");
    write_text(processes, "}");
    if (fd >= 0) {
        write_threads(threads, fd, pid);
        close(fd);
    }
}

static int process_facts(uint32_t pid, json *processes, json *threads) {
    write_text(processes, "[");
    write_text(threads, "[");
    if (pid) {
        write_process(processes, threads, pid);
    } else {
        DIR *proc = opendir("/proc");
        if (!proc) return errno;
        while (!processes->error && !threads->error) {
            errno = 0;
            const struct dirent *entry = readdir(proc);
            if (!entry) {
                processes->error = errno;
                break;
            }
            if (entry->d_name[0] < '0' || entry->d_name[0] > '9') continue;
            char *end;
            unsigned long number = strtoul(entry->d_name, &end, 10);
            if (!*end && number > 0 && number <= INT_MAX)
                write_process(processes, threads, (uint32_t)number);
        }
        closedir(proc);
    }
    write_text(processes, "]");
    write_text(threads, "]");
    return processes->error ? processes->error : threads->error;
}

int pp_facts(uint32_t pid, uint32_t after, pp_body *out) {
    json processes = {0}, threads = {0}, reply = {0};
    pp_body crashes = {0}, logs = {0};
    uint32_t through = after;
    int error = process_facts(pid, &processes, &threads);
    if (!error) {
        pthread_mutex_lock(&event_lock);
        error = pp_collect_logs();
        if (!error) error = pp_collect_crashes();
        if (!error) {
            through = last_matching_cursor(pid, after);
            error = pp_crashes(pid, after, through, &crashes);
        }
        if (!error) error = pp_logs(pid, after, through, &logs);
        pthread_mutex_unlock(&event_lock);
    }
    if (!error) {
        write_format(&reply, "{\"cursor\":%" PRIu32 ",\"processes\":", through);
        write_bytes(&reply, processes.body.data, processes.body.length);
        write_text(&reply, ",\"threads\":");
        write_bytes(&reply, threads.body.data, threads.body.length);
        write_text(&reply, ",\"crashes\":");
        write_bytes(&reply, crashes.data, crashes.length);
        write_text(&reply, ",\"logs\":");
        write_bytes(&reply, logs.data, logs.length);
        write_text(&reply, "}");
        error = finish_json(&reply, out);
    }
    free(processes.body.data);
    free(threads.body.data);
    free(crashes.data);
    free(logs.data);
    return error;
}
