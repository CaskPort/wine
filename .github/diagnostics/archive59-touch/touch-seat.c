/* Diagnostic-only module for the isolated Weston 13 test job. No desktop seat. */
#define _POSIX_C_SOURCE 200809L
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <wayland-server-core.h>
#include <libweston/libweston.h>
#include <libweston/backend.h>
#include <libweston/weston-log.h>

/* Internal, exported functions; signatures pinned to Weston 13.0.0. */
struct weston_touch_device_ops;
void weston_seat_init(struct weston_seat *, struct weston_compositor *, const char *);
void weston_seat_release(struct weston_seat *);
int weston_seat_init_touch(struct weston_seat *);
void weston_seat_release_touch(struct weston_seat *);
int weston_seat_init_pointer(struct weston_seat *);
void weston_seat_release_pointer(struct weston_seat *);
int weston_seat_init_keyboard(struct weston_seat *, struct xkb_keymap *);
void weston_seat_release_keyboard(struct weston_seat *);
struct weston_touch_device *weston_touch_create_touch_device(struct weston_touch *,
    const char *, void *, const struct weston_touch_device_ops *);
void weston_touch_device_destroy(struct weston_touch_device *);

struct test {
    struct wl_listener destroy;
    struct weston_compositor *ec;
    struct wl_event_source *source;
    struct weston_seat seat;
    struct weston_touch_device *device;
    int fd, id, phase;
    bool pointer, keyboard, touch;
    uint32_t surface;
};

static void cleanup(struct wl_listener *l, void *unused)
{
    struct test *d = wl_container_of(l, d, destroy);
    (void)unused;
    if (d->source) wl_event_source_remove(d->source);
    if (d->fd >= 0) close(d->fd);
    if (d->device) weston_touch_device_destroy(d->device);
    if (d->touch) weston_seat_release_touch(&d->seat);
    if (d->keyboard) weston_seat_release_keyboard(&d->seat);
    if (d->pointer) weston_seat_release_pointer(&d->seat);
    weston_seat_release(&d->seat);
    free(d);
}

static int drive(int fd, uint32_t mask, void *data)
{
    struct test *d = data;
    struct timespec ts;
    struct weston_coord_global middle = { .c = weston_coord(320,240) };
    struct weston_coord_global pos;
    struct weston_coord_surface local;
    struct weston_view *view;
    uint32_t sid;
    const int type[] = {WL_TOUCH_DOWN, WL_TOUCH_MOTION, WL_TOUCH_UP};
    char cmd;
    (void)mask;
    if (read(fd, &cmd, 1) != 1) return 0;
    view = weston_compositor_pick_view(d->ec, middle);
    if (!view || !view->surface || !view->surface->resource ||
        view->surface->width != 640 || view->surface->height != 480) {
        weston_log("TOUCH59 NO_TARGET\n");
        return 0;
    }
    sid = wl_resource_get_id(view->surface->resource);
    if (cmd == '?') {
        weston_log("TOUCH59 TARGET surface=%u\n", sid);
        return 0;
    }
    if (d->phase >= 3 || cmd != "DMU"[d->phase] ||
        (d->phase && d->surface != sid)) {
        weston_log("TOUCH59 INVALID_PHASE\n");
        return 0;
    }
    d->surface = sid;
    local = weston_coord_global_to_surface(view, middle);
    local.c = d->phase ? weston_coord(320,240) : weston_coord(100,100);
    pos = weston_coord_surface_to_global(view, local);
    if (weston_compositor_pick_view(d->ec, pos) != view) {
        weston_log("TOUCH59 NO_TARGET\n");
        return 0;
    }
    clock_gettime(CLOCK_MONOTONIC, &ts);
    notify_touch(d->device, &ts, d->id, cmd == 'U' ? NULL : &pos, type[d->phase]);
    notify_touch_frame(d->device);
    d->phase++;
    weston_log("TOUCH59 ACK %c id=%d surface=%u\n", cmd, d->id, sid);
    return 0;
}

WL_EXPORT int wet_module_init(struct weston_compositor *ec, int *argc, char *argv[])
{
    const char *id = getenv("TOUCH59_ID"), *fifo = getenv("TOUCH59_FIFO");
    const char *where = getenv("RUNNER_ENVIRONMENT");
    struct test *d;
    (void)argc; (void)argv;
    if (!where || strcmp(where,"github-hosted") || getenv("DISPLAY") || !fifo ||
        !id || strlen(id) != 1 || !strchr("017", *id)) return -1;
    d = calloc(1, sizeof(*d));
    if (!d) return -1;
    d->id = *id - '0';
    d->ec = ec;
    d->fd = -1;
    weston_seat_init(&d->seat, ec, "touch-59");
    if (weston_seat_init_pointer(&d->seat) < 0) goto failed;
    d->pointer = true;
    if (weston_seat_init_keyboard(&d->seat, NULL) < 0) goto failed;
    d->keyboard = true;
    if (weston_seat_init_touch(&d->seat) < 0) goto failed;
    d->touch = true;
    d->device = weston_touch_create_touch_device(d->seat.touch_state, "touch-59", NULL, NULL);
    if (!d->device) goto failed;
    d->fd = open(fifo, O_RDWR | O_NONBLOCK | O_CLOEXEC);
    if (d->fd < 0) goto failed;
    d->source = wl_event_loop_add_fd(wl_display_get_event_loop(ec->wl_display), d->fd,
        WL_EVENT_READABLE, drive, d);
    if (!d->source) goto failed;
    d->destroy.notify = cleanup;
    if (!weston_compositor_add_destroy_listener_once(ec, &d->destroy, cleanup)) goto failed;
    weston_log("TOUCH59 READY id=%d\n", d->id);
    return 0;
failed:
    cleanup(&d->destroy, NULL);
    return -1;
}
