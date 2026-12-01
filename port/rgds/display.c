#define _GNU_SOURCE
#define _FILE_OFFSET_BITS 64
#include "display.h"
#include "performance.h"

#include <drm.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>

static int fd = -1;
static uint32_t connector, crtc;
static unsigned crtc_index;
static drmModeModeInfo mode;
static drmModeCrtc *previous;
static int front, pending;
static int modeset;
static int game_flip;
static unsigned game_frames;
static unsigned view_x, view_y, view_width, view_height;
static struct scanout {
    uint32_t handle, fb, pitch;
    size_t size;
    void *map;
} buffers[2];

void rgds_display_close(void) {
    if (fd < 0) return;
    if (previous) {
        if (modeset) {
            drmModeSetCrtc(fd, crtc, previous->buffer_id, previous->x, previous->y,
                           previous->mode_valid ? &connector : NULL, previous->mode_valid,
                           previous->mode_valid ? &previous->mode : NULL);
        }
        drmModeFreeCrtc(previous);
        previous = NULL;
    }
    for (int i = 0; i < 2; ++i) {
        struct scanout *b = &buffers[i];
        if (b->map) munmap(b->map, b->size);
        if (b->fb) drmModeRmFB(fd, b->fb);
        if (b->handle) {
            struct drm_mode_destroy_dumb request = { .handle = b->handle };
            drmIoctl(fd, DRM_IOCTL_MODE_DESTROY_DUMB, &request);
        }
        *b = (struct scanout){0};
    }
    close(fd);
    fd = -1;
    front = pending = modeset = 0;
}

unsigned rgds_display_game_frames(void) {
    return game_frames;
}

static int create_scanout(struct scanout *b) {
    struct drm_mode_create_dumb create = { .width = mode.hdisplay, .height = mode.vdisplay, .bpp = 32 };
    if (drmIoctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &create)) return -1;
    b->handle = create.handle;
    b->size = create.size;
    b->pitch = create.pitch;
    if (drmModeAddFB(fd, create.width, create.height, 24, 32, b->pitch, b->handle, &b->fb)) return -1;
    struct drm_mode_map_dumb map = { .handle = b->handle };
    if (drmIoctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &map)) return -1;
    void *pixels = mmap(NULL, b->size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, map.offset);
    if (pixels == MAP_FAILED) return -1;
    b->map = pixels;
    return 0;
}

int rgds_display_open(void) {
    const char *panel = getenv("SDL_KMSDRM_FIRST");
    unsigned selected = panel && !strcmp(panel, "DSI-1") ? 1 : 2;
    fd = open("/dev/dri/card0", O_RDWR | O_CLOEXEC);
    if (fd < 0) return -1;
    drmModeRes *resources = drmModeGetResources(fd);
    crtc = 0;
    for (int i = 0; resources && i < resources->count_connectors && !crtc; ++i) {
        drmModeConnector *c = drmModeGetConnector(fd, resources->connectors[i]);
        if (!c) continue;
        if (c->connector_type == DRM_MODE_CONNECTOR_DSI && c->connector_type_id == selected &&
            c->connection == DRM_MODE_CONNECTED && c->count_modes) {
            connector = c->connector_id;
            mode = c->modes[0];
            for (int k = -1; k < c->count_encoders && !crtc; ++k) {
                drmModeEncoder *encoder = drmModeGetEncoder(fd, k < 0 ? c->encoder_id : c->encoders[k]);
                if (!encoder) continue;
                crtc = encoder->crtc_id;
                for (int j = 0; j < resources->count_crtcs && !crtc; ++j) {
                    if (encoder->possible_crtcs & (1u << j)) crtc = resources->crtcs[j];
                }
                drmModeFreeEncoder(encoder);
            }
        }
        drmModeFreeConnector(c);
    }
    if (resources) {
        for (int i = 0; i < resources->count_crtcs; ++i) {
            if (resources->crtcs[i] == crtc) crtc_index = i;
        }
        drmModeFreeResources(resources);
    }
    if (crtc && !create_scanout(&buffers[0]) && !create_scanout(&buffers[1])) {
        previous = drmModeGetCrtc(fd, crtc);
        if (previous && !drmModeSetCrtc(fd, crtc, buffers[0].fb, 0, 0, &connector, 1, &mode)) {
            /* Use the largest centered rectangle with exactly four units by three. */
            unsigned unit = mode.hdisplay / 4;
            if (unit > mode.vdisplay / 3) unit = mode.vdisplay / 3;
            view_width = unit * 4;
            view_height = unit * 3;
            view_x = (mode.hdisplay - view_width) / 2;
            view_y = (mode.vdisplay - view_height) / 2;
            fprintf(stderr, "DRM: DSI-%u %ux%u, viewport 4:3 %ux%u at %u,%u\n",
                    selected, mode.hdisplay, mode.vdisplay, view_width, view_height, view_x, view_y);
            modeset = 1;
            return 0;
        }
    }
    rgds_display_close();
    return -1;
}

static void flipped(int display_fd, unsigned frame, unsigned sec, unsigned usec, void *data) {
    (void)display_fd; (void)frame; (void)data;
    front ^= 1;
    pending = 0;
    if (game_flip) ++game_frames;
    rgds_perf_flip(sec, usec, game_flip);
}

int rgds_display_wait_vblank(void) {
    if (fd < 0) return -1;
    drmVBlank request = {0};
    request.request.type = DRM_VBLANK_RELATIVE |
        ((crtc_index << DRM_VBLANK_HIGH_CRTC_SHIFT) & DRM_VBLANK_HIGH_CRTC_MASK);
    request.request.sequence = 1;
    return drmWaitVBlank(fd, &request);
}

void rgds_display_present(const uint32_t *pixels, int width, int height, int game_frame) {
    if (fd < 0) return;
    struct pollfd wait = { .fd = fd, .events = POLLIN };
    drmEventContext events = { .version = 2, .page_flip_handler = flipped };
    if (pending && (poll(&wait, 1, 40) <= 0 || drmHandleEvent(fd, &events) || pending)) {
        if (game_frame) rgds_perf_drop(1);
        return;
    }
    struct scanout *b = &buffers[front ^ 1];
    unsigned columns[view_width];
    for (unsigned x = 0; x < view_width; ++x) columns[x] = width - 1 - x * width / view_width;
    for (unsigned y = 0; y < view_height; ++y) {
        const uint32_t *src = pixels + (height - 1 - y * height / view_height) * width;
        uint32_t *dst = (uint32_t *)((char *)b->map + (view_y + y) * b->pitch) + view_x;
        for (unsigned x = 0; x < view_width; ++x) dst[x] = src[columns[x]];
    }
    if (!drmModePageFlip(fd, crtc, b->fb, DRM_MODE_PAGE_FLIP_EVENT, NULL)) {
        pending = 1;
        game_flip = game_frame;
        if (poll(&wait, 1, 40) > 0) drmHandleEvent(fd, &events);
    } else if (game_frame) {
        rgds_perf_drop(1);
    }
}
