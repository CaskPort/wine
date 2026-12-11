/* Wayland seat injector for t_5f76d60f (hosted-only weston harness).
 *
 * Speaks the private weston_test protocol served by weston-test.so (which
 * is built from the weston 13.0.0 source inside the runner's isolated dir
 * and never installed) to drive the compositor's own test seat:
 * move_pointer / send_button / send_key.
 *
 * Input travels compositor seat -> winewayland driver -> Win32 observer.
 * Win32-side injection is forbidden; this tool owns no Wine window.
 *
 * Build (hosted only): wayland-scanner generates
 * weston-test-client-protocol.h from the SAME weston source the compositor
 * is built from, then:
 *   cc -o wayland_seat_inject wayland_seat_inject.c $(pkg-config --cflags --libs wayland-client)
 *
 * CLI: wayland_seat_inject <cmd>...  (WAYLAND_DISPLAY + XDG_RUNTIME_DIR via env)
 *   move X Y      : test-seat pointer to absolute output coords
 *   click [BTN]   : press+release button (default 272 = BTN_LEFT)
 *   key CODE      : press+release evdev key (e.g. 30 = KEY_A)
 *   keydown CODE  : press only
 *   keyup CODE    : release only
 *   sleep MS      : pause
 * Logs INJECT lines: bound seats + caps (what a client like Wine sees)
 * and seat pointer_position feedback from the compositor.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <wayland-client.h>
#include <linux/input-event-codes.h>

#include "weston-test-client-protocol.h"

static struct wl_display *g_display;
static struct weston_test *g_test;
static int g_seat_count;

static void seat_caps(void *data, struct wl_seat *seat, uint32_t caps)
{
    printf("INJECT seat caps: pointer=%d keyboard=%d touch=%d\n",
           !!(caps & WL_SEAT_CAPABILITY_POINTER),
           !!(caps & WL_SEAT_CAPABILITY_KEYBOARD),
           !!(caps & WL_SEAT_CAPABILITY_TOUCH));
    fflush(stdout);
}

static void seat_name(void *data, struct wl_seat *seat, const char *name)
{
    printf("INJECT seat name: %s\n", name);
    fflush(stdout);
}

static const struct wl_seat_listener seat_listener = {
    seat_caps,
    seat_name
};

static void registry_global(void *data, struct wl_registry *reg, uint32_t id,
                            const char *iface, uint32_t ver)
{
    int probe_only = *(int *)data;
    printf("INJECT global: %s v%u id=%u\n", iface, ver, id);
    if (strcmp(iface, "weston_test") == 0 && !probe_only)
    {
        g_test = wl_registry_bind(reg, id, &weston_test_interface, 1);
        printf("INJECT bound weston_test v1 id=%u\n", id);
    }
    else if (strcmp(iface, "wl_seat") == 0)
    {
        struct wl_seat *s =
            wl_registry_bind(reg, id, &wl_seat_interface, 5);
        wl_seat_add_listener(s, &seat_listener, NULL);
        printf("INJECT bound wl_seat id=%u (#%d)\n", id, ++g_seat_count);
    }
    fflush(stdout);
}

static void registry_remove(void *data, struct wl_registry *reg, uint32_t id)
{
}

static const struct wl_registry_listener registry_listener = {
    registry_global,
    registry_remove
};

static void pointer_pos(void *data, struct weston_test *t,
                        wl_fixed_t fx, wl_fixed_t fy)
{
    printf("INJECT seat pointer_position x=%d y=%d\n",
           wl_fixed_to_int(fx), wl_fixed_to_int(fy));
    fflush(stdout);
}

static const struct weston_test_listener test_listener = {
    pointer_pos
};

static void now3(uint32_t *hi, uint32_t *lo, uint32_t *nsec)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    *hi = (uint32_t)((uint64_t)ts.tv_sec >> 32);
    *lo = (uint32_t)ts.tv_sec;
    *nsec = (uint32_t)ts.tv_nsec;
}

static int flush_sync(void)
{
    if (wl_display_roundtrip(g_display) < 0)
    {
        fprintf(stderr, "INJECT FATAL: roundtrip failed (compositor dead?)\n");
        return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    struct wl_registry *reg;
    uint32_t hi, lo, nsec;
    int i;

    if (argc < 2)
    {
        fprintf(stderr, "usage: %s probe | move X Y | click [BTN] | key CODE | keydown CODE | keyup CODE | sleep MS ...\n", argv[0]);
        return 2;
    }
    g_display = wl_display_connect(NULL);
    if (!g_display)
    {
        fprintf(stderr, "INJECT wl_display_connect failed (WAYLAND_DISPLAY=%s)\n",
                getenv("WAYLAND_DISPLAY") ? getenv("WAYLAND_DISPLAY") : "<unset>");
        return 1;
    }
    {
        /* probe: list globals + seat caps, never bind weston_test
         * (the test global supports exactly one binder per compositor;
         * anything else — e.g. wayland-info enumeration — poisons it). */
        int probe_only = (argc == 2 && strcmp(argv[1], "probe") == 0);
        reg = wl_display_get_registry(g_display);
        wl_registry_add_listener(reg, &registry_listener, &probe_only);
        if (wl_display_roundtrip(g_display) < 0 || wl_display_roundtrip(g_display) < 0)
        {
            fprintf(stderr, "INJECT FATAL: initial roundtrip failed\n");
            return 1;
        }
        if (probe_only)
        {
            printf("INJECT probe done seats=%d\n", g_seat_count);
            return g_seat_count > 0 ? 0 : 1;
        }
    }
    if (!g_test)
    {
        fprintf(stderr, "INJECT weston_test global not advertised (seats seen: %d)\n", g_seat_count);
        return 1;
    }
    weston_test_add_listener(g_test, &test_listener, NULL);
    printf("INJECT seats seen: %d\n", g_seat_count);
    fflush(stdout);

    for (i = 1; i < argc;)
    {
        if (strcmp(argv[i], "move") == 0 && i + 2 < argc)
        {
            int x = atoi(argv[i + 1]), y = atoi(argv[i + 2]);
            now3(&hi, &lo, &nsec);
            weston_test_move_pointer(g_test, hi, lo, nsec, x, y);
            printf("INJECT move %d %d\n", x, y);
            if (flush_sync()) return 1;
            i += 3;
        }
        else if (strcmp(argv[i], "click") == 0)
        {
            int btn = (i + 1 < argc && argv[i + 1][0] >= '0' && argv[i + 1][0] <= '9')
                      ? atoi(argv[i + 1]) : BTN_LEFT;
            if (btn != BTN_LEFT) i++;
            now3(&hi, &lo, &nsec);
            weston_test_send_button(g_test, hi, lo, nsec, btn, 1);
            if (flush_sync()) return 1;
            usleep(120 * 1000);
            now3(&hi, &lo, &nsec);
            weston_test_send_button(g_test, hi, lo, nsec, btn, 0);
            printf("INJECT click btn=%d\n", btn);
            if (flush_sync()) return 1;
            i += 1;
        }
        else if (strcmp(argv[i], "key") == 0 && i + 1 < argc)
        {
            int code = atoi(argv[i + 1]);
            now3(&hi, &lo, &nsec);
            weston_test_send_key(g_test, hi, lo, nsec, code, 1);
            if (flush_sync()) return 1;
            usleep(150 * 1000);
            now3(&hi, &lo, &nsec);
            weston_test_send_key(g_test, hi, lo, nsec, code, 0);
            printf("INJECT key code=%d\n", code);
            if (flush_sync()) return 1;
            i += 2;
        }
        else if ((strcmp(argv[i], "keydown") == 0 || strcmp(argv[i], "keyup") == 0) && i + 1 < argc)
        {
            int code = atoi(argv[i + 1]);
            int press = strcmp(argv[i], "keydown") == 0;
            now3(&hi, &lo, &nsec);
            weston_test_send_key(g_test, hi, lo, nsec, code, press ? 1 : 0);
            printf("INJECT %s code=%d\n", press ? "keydown" : "keyup", code);
            if (flush_sync()) return 1;
            i += 2;
        }
        else if (strcmp(argv[i], "sleep") == 0 && i + 1 < argc)
        {
            usleep((useconds_t)(atoi(argv[i + 1]) * 1000));
            i += 2;
        }
        else
        {
            fprintf(stderr, "INJECT unknown cmd: %s\n", argv[i]);
            return 2;
        }
        fflush(stdout);
    }
    if (wl_display_roundtrip(g_display) < 0)
    {
        fprintf(stderr, "INJECT FATAL: final roundtrip failed\n");
        return 1;
    }
    printf("INJECT done seats=%d\n", g_seat_count);
    return 0;
}
