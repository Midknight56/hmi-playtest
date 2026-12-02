// SPDX-License-Identifier: Apache-2.0
#include "probe.h"
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/neutrino.h>
#include <sys/resmgr.h>

/* Write one complete probe request. Read its reply in as many reads as needed.
 * Each open keeps its own reply and must drain it before the next write. */
typedef struct {
    iofunc_ocb_t base;
    size_t sent, total;
    uint8_t header[PP_HEADER_SIZE], error[128];
    uint8_t *body;
} device_file;

static pp_screen *device_screen;

static iofunc_ocb_t *file_alloc(resmgr_context_t *ctp, iofunc_attr_t *attr) {
    (void)ctp;
    (void)attr;
    device_file *file = calloc(1, sizeof *file);
    if (!file) return NULL;
    return &file->base;
}

static void file_free(iofunc_ocb_t *ocb) {
    device_file *file = (device_file *)ocb;
    if (file->body != file->error) free(file->body);
    free(file);
}

static int handle_request(pp_header *h, const uint8_t *p, pp_body *out) {
    switch (h->type) {
    case PP_HELLO:
        return h->length ? EINVAL : 0;
    case PP_GET_FRAME:
        h->type = PP_FRAME;
        return h->length == 4 ? pp_frame(device_screen, pp_get32(p), out) : EINVAL;
    case PP_INJECT: {
        if (h->length != 24) return EINVAL;
        pp_action action = {pp_get32(p), pp_get32(p+4), pp_get32(p+8),
                            pp_get32(p+12), pp_get32(p+16), pp_get32(p+20)};
        h->type = PP_ACK;
        return pp_inject(device_screen, &action);
    }
    case PP_WAIT:
        h->type = PP_CHANGE;
        return h->length == 8 ? pp_wait(device_screen, pp_get32(p), pp_get32(p+4), out) : EINVAL;
    case PP_FACTS:
        h->type = PP_FACTS_REPLY;
        return h->length == 8 ? pp_facts(pp_get32(p), pp_get32(p+4), out) : EINVAL;
    default:
        return ENOTSUP;
    }
}

static int device_write(resmgr_context_t *ctp, io_write_t *msg, iofunc_ocb_t *ocb) {
    int error = iofunc_write_verify(ctp, msg, ocb, NULL);
    if (error) return error;
    if (msg->i.xtype != _IO_XTYPE_NONE || !(ocb->ioflag & _IO_FLAG_RD)) return EINVAL;
    device_file *file = (device_file *)ocb;
    if (file->total) return EBUSY;

    uint8_t bytes[PP_HEADER_SIZE + 24];
    uint64_t size = _IO_WRITE_GET_NBYTES(msg);
    if (size < PP_HEADER_SIZE || size > sizeof bytes) return EINVAL;
    ssize_t got = resmgr_msgget(ctp, bytes, (size_t)size, sizeof msg->i);
    if (got < 0) return errno;
    pp_header h;
    if ((uint64_t)got != size || pp_decode(bytes, &h) || h.length != size - PP_HEADER_SIZE)
        return EINVAL;

    pp_body out = {0};
    error = handle_request(&h, bytes + PP_HEADER_SIZE, &out);
    if (error) {
        free(out.data);
        uint32_t code = error == ENOTSUP ? PP_UNSUPPORTED :
                        error == EINVAL ? PP_BAD_REQUEST : PP_TARGET_ERROR;
        pp_put32(file->error, code);
        snprintf((char *)file->error + 4, sizeof file->error - 4, "%s", strerror(error));
        out.data = file->error;
        out.length = 4 + strlen((char *)file->error + 4);
        h.type = PP_ERROR;
    }
    h.length = out.length;
    if (pp_encode(file->header, &h)) {
        if (!error) free(out.data);
        return EOVERFLOW;
    }
    file->body = out.data;
    file->total = PP_HEADER_SIZE + out.length;
    _IO_SET_WRITE_NBYTES(ctp, size);
    return _RESMGR_NPARTS(0);
}

static int device_read(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb) {
    int error = iofunc_read_verify(ctp, msg, ocb, NULL);
    if (error) return error;
    if (msg->i.xtype != _IO_XTYPE_NONE) return EINVAL;

    device_file *file = (device_file *)ocb;
    uint64_t wanted = _IO_READ_GET_NBYTES(msg);
    size_t count = file->total - file->sent;
    if (wanted < count) count = (size_t)wanted;
    if (!count) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }

    iov_t parts[2];
    int n = 0;
    size_t header_bytes = 0;
    if (file->sent < PP_HEADER_SIZE) {
        header_bytes = PP_HEADER_SIZE - file->sent;
        if (header_bytes > count) header_bytes = count;
        SETIOV(&parts[n], file->header + file->sent, header_bytes);
        ++n;
    }
    if (count > header_bytes) {
        size_t offset = file->sent + header_bytes - PP_HEADER_SIZE;
        SETIOV(&parts[n], file->body + offset, count - header_bytes);
        ++n;
    }
    if (MsgReplyv(ctp->rcvid, (int)count, parts, n) == 0) {
        file->sent += count;
        if (file->sent == file->total) {
            if (file->body != file->error) free(file->body);
            file->body = NULL;
            file->sent = file->total = 0;
        }
    }
    return _RESMGR_NOREPLY;
}

static void *device_loop(void *arg) {
    dispatch_context_t *ctx = arg;
    for (;;) {
        dispatch_context_t *ready = dispatch_block(ctx);
        if (ready) {
            ctx = ready;
            dispatch_handler(ctx);
        } else if (errno != EINTR) {
            break;
        }
    }
    dispatch_context_free(ctx);
    return NULL;
}

int pp_resmgr_start(pp_screen *screen) {
    static iofunc_funcs_t files = {.nfuncs = _IOFUNC_NFUNCS,
                                  .ocb_calloc = file_alloc, .ocb_free = file_free};
    static iofunc_mount_t mount = {.funcs = &files};
    static iofunc_attr_t attr;
    static resmgr_connect_funcs_t connect;
    static resmgr_io_funcs_t io;
    dispatch_t *dispatch = dispatch_create();
    if (!dispatch) return errno;
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect, _RESMGR_IO_NFUNCS, &io);
    io.read = device_read;
    io.write = device_write;
    iofunc_attr_init(&attr, S_IFCHR | 0600, NULL, NULL);
    attr.mount = &mount;
    int id = resmgr_attach(dispatch, NULL, "/dev/playprobe", _FTYPE_ANY, 0, &connect, &io, &attr);
    int error = errno;
    if (id >= 0) {
        dispatch_context_t *ctx = dispatch_context_alloc(dispatch);
        error = errno;
        if (ctx) {
            device_screen = screen;
            pthread_t thread;
            error = pthread_create(&thread, NULL, device_loop, ctx);
            if (!error) {
                pthread_detach(thread);
                return 0;
            }
            dispatch_context_free(ctx);
        }
        resmgr_detach(dispatch, id, _RESMGR_DETACH_ALL);
    }
    dispatch_destroy(dispatch);
    return error;
}
