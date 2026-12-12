/* seat_drive.c — hosted-only Weston seat-drive module for t_5f76d60f.
 *
 * A minimal Weston module loaded ONLY inside the runner's isolated
 * headless Weston (never installed on any desktop). It owns a private
 * seat ("seat-drive") and drives the compositor's own input path —
 * notify_motion / notify_button / notify_key / notify_pointer_frame —
 * from a line-based FIFO. Input therefore travels the real compositor
 * seat dispatch: seat -> wl_pointer/wl_keyboard protocol -> Wine
 * winewayland driver -> Win32 observer. Win32-side injection is
 * forbidden; this module owns no Wine window.
 *
 * Why not the weston_test protocol: plain `weston
 * --modules=test-plugin.so` passes test_data=NULL, so the first
 * weston_test bind hits `assert(!tsd->wl_client)` on a NULL tsd and
 * SIGSEGVs (gdb-proven, runs 48877773319/48885892283). Driving the
 * same notify_* calls in-process from our own seat uses the identical
 * seat dispatch without the test-harness global.
 *
 * FIFO protocol (one command per line, LF terminated):
 *   move ABS <x> <y>     absolute pointer motion to output coords
 *   move REL <dx> <dy>    relative pointer motion
 *   button <code> <0|1>  pointer button release/press (272 = BTN_LEFT)
 *   key <code> <0|1>      keyboard key release/press (evdev, 30 = KEY_A)
 *   focus <x> <y>         pick top view at (x,y), give it keyboard focus
 *   unfocus               drop keyboard focus
 *   quit                  stop driving (module stays loaded)
 *
 * FIFO path comes from $SEAT_DRIVE_FIFO (set by the harness launcher).
 * Every action logs a SEATDRIVE line to the Weston log.
 *
 * Build (hosted only, against the weston 13.0.0 source the compositor
 * is built from; $WESTON_SRC = source dir, $WESTON_BUILD = meson build
 * dir, $WESTON_ISO = install prefix):
 *   cc -shared -fPIC -o seat-drive.so scripts/tests/seat_drive.c \
 *     -I"$WESTON_SRC/include" -I"$WESTON_SRC" \
 *     "$WESTON_BUILD/libweston/libweston-13.so" \
 *     $(pkg-config --cflags wayland-server pixman-1) -lwayland-server
 */
#define _POSIX_C_SOURCE 200809L

#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <wayland-server-core.h>

#include <libweston/libweston.h>
#include <libweston/backend.h>
#include <libweston/weston-log.h>

/* Seat lifecycle (weston_seat_init/release, init/release_pointer/keyboard)
 * is internal API: declared in the weston source tree, not in the installed
 * headers. Forward declarations mirror the in-tree signatures (verified
 * against $WESTON_SRC in the hosted bring-up dump, section N); the link
 * step uses -Wl,--no-undefined against the built libweston so any drift
 * fails loudly instead of warning-and-hoping. */
struct xkb_keymap;
void weston_seat_init(struct weston_seat *seat,
		      struct weston_compositor *ec, const char *seat_name);
int weston_seat_init_pointer(struct weston_seat *seat);
int weston_seat_init_keyboard(struct weston_seat *seat,
			      struct xkb_keymap *keymap);
void weston_seat_release(struct weston_seat *seat);
void weston_seat_release_pointer(struct weston_seat *seat);
void weston_seat_release_keyboard(struct weston_seat *seat);

#define SEAT_NAME "seat-drive"
#define LINE_MAX 256

struct seat_drive {
	struct weston_compositor *ec;
	struct weston_seat seat;
	struct wl_listener destroy_listener;
	struct wl_event_source *fifo_source;
	int fifo_fd;
	char fifo_path[256];
	bool pointer_inited;
	bool keyboard_inited;
	bool quit;
};

static void
drive_log(const char *fmt, ...)
{
	/* Dual sink: weston_log lands in the --log file (CI greps it for
	 * evidence); stderr keeps the Actions step log readable live. */
	char msg[768];
	va_list ap;

	va_start(ap, fmt);
	vsnprintf(msg, sizeof(msg), fmt, ap);
	va_end(ap);
	weston_log("SEATDRIVE %s\n", msg);
	fprintf(stderr, "SEATDRIVE %s\n", msg);
}

static void
drive_now(struct timespec *t)
{
	clock_gettime(CLOCK_MONOTONIC, t);
}

static int
drive_do_move(struct seat_drive *d, bool absolute, int x, int y)
{
	struct timespec time;
	struct weston_pointer *pointer;
	struct weston_pointer_motion_event event = { 0 };
	struct weston_coord_global pos;

	if (!d->pointer_inited) {
		drive_log("ERROR move: pointer not initialised");
		return -1;
	}
	pointer = weston_seat_get_pointer(&d->seat);
	if (!pointer) {
		drive_log("ERROR move: no pointer on seat");
		return -1;
	}
	drive_now(&time);
	pos.c = weston_coord(x, y);
	if (absolute) {
		notify_motion_absolute(&d->seat, &time, pos);
		drive_log("move ABS %d %d", x, y);
	} else {
		event = (struct weston_pointer_motion_event){
			.mask = WESTON_POINTER_MOTION_REL,
			.rel = weston_coord_global_sub(pos, pointer->pos).c,
		};
		notify_motion(&d->seat, &time, &event);
		drive_log("move REL %d %d", x, y);
	}
	notify_pointer_frame(&d->seat);
	return 0;
}

static int
drive_do_button(struct seat_drive *d, int32_t code, int press)
{
	struct timespec time;

	if (!d->pointer_inited) {
		drive_log("ERROR button: pointer not initialised");
		return -1;
	}
	drive_now(&time);
	notify_button(&d->seat, &time, code,
		      press ? WL_POINTER_BUTTON_STATE_PRESSED
			    : WL_POINTER_BUTTON_STATE_RELEASED);
	notify_pointer_frame(&d->seat);
	drive_log("button code=%d %s", code, press ? "press" : "release");
	return 0;
}

static int
drive_do_key(struct seat_drive *d, uint32_t code, int press)
{
	struct timespec time;

	if (!d->keyboard_inited) {
		drive_log("ERROR key: keyboard not initialised");
		return -1;
	}
	drive_now(&time);
	notify_key(&d->seat, &time, code,
		   press ? WL_KEYBOARD_KEY_STATE_PRESSED
			 : WL_KEYBOARD_KEY_STATE_RELEASED,
		   STATE_UPDATE_AUTOMATIC);
	drive_log("key code=%u %s", code, press ? "press" : "release");
	return 0;
}

static int
drive_do_focus(struct seat_drive *d, bool set, int x, int y)
{
	struct weston_keyboard *keyboard;
	struct weston_view *view = NULL;
	struct weston_surface *surface = NULL;

	if (!d->keyboard_inited) {
		drive_log("ERROR focus: keyboard not initialised");
		return -1;
	}
	keyboard = weston_seat_get_keyboard(&d->seat);
	if (!keyboard) {
		drive_log("ERROR focus: no keyboard on seat");
		return -1;
	}
	if (set) {
		struct weston_coord_global pos;
		pos.c = weston_coord(x, y);
		view = weston_compositor_pick_view(d->ec, pos);
		if (view)
			surface = view->surface;
		if (!surface) {
			drive_log("focus %d %d: no view (surface=NULL)", x, y);
			return -1;
		}
		weston_seat_set_keyboard_focus(&d->seat, surface);
		notify_keyboard_focus_in(&d->seat, &keyboard->keys,
					 STATE_UPDATE_AUTOMATIC);
		drive_log("focus %d %d: surface=%p", x, y, (void *)surface);
	} else {
		notify_keyboard_focus_out(&d->seat);
		weston_seat_set_keyboard_focus(&d->seat, NULL);
		drive_log("unfocus");
	}
	return 0;
}

static int
drive_run_line(struct seat_drive *d, const char *line)
{
	char op[16] = { 0 };
	char mode[16] = { 0 };
	int a = 0, b = 0;

	if (sscanf(line, "%15s", op) != 1)
		return 0;
	if (strcmp(op, "move") == 0) {
		if (sscanf(line, "%*s %15s %d %d", mode, &a, &b) != 3) {
			drive_log("ERROR bad move line: %s", line);
			return -1;
		}
		if (strcmp(mode, "ABS") == 0)
			return drive_do_move(d, true, a, b);
		if (strcmp(mode, "REL") == 0)
			return drive_do_move(d, false, a, b);
		drive_log("ERROR bad move mode: %s", line);
		return -1;
	}
	if (strcmp(op, "button") == 0) {
		if (sscanf(line, "%*s %d %d", &a, &b) != 2)
			return -1;
		return drive_do_button(d, a, b);
	}
	if (strcmp(op, "key") == 0) {
		if (sscanf(line, "%*s %d %d", &a, &b) != 2)
			return -1;
		return drive_do_key(d, (uint32_t)a, b);
	}
	if (strcmp(op, "focus") == 0) {
		if (sscanf(line, "%*s %d %d", &a, &b) != 2)
			return -1;
		return drive_do_focus(d, true, a, b);
	}
	if (strcmp(op, "unfocus") == 0)
		return drive_do_focus(d, false, 0, 0);
	if (strcmp(op, "quit") == 0) {
		d->quit = true;
		drive_log("quit");
		return 0;
	}
	drive_log("ERROR unknown command: %s", line);
	return -1;
}

static int
drive_fifo_cb(int fd, uint32_t mask, void *data)
{
	struct seat_drive *d = data;
	static char buf[LINE_MAX];
	static size_t len = 0;
	ssize_t n;

	(void)mask;
	for (;;) {
		if (len >= sizeof(buf) - 1) {
			drive_log("ERROR line too long, dropping");
			len = 0;
		}
		n = read(fd, buf + len, sizeof(buf) - 1 - len);
		if (n < 0) {
			if (errno == EAGAIN || errno == EWOULDBLOCK)
				return 1;
			drive_log("ERROR fifo read: %s", strerror(errno));
			return 1;
		}
		if (n == 0) {
			/* All writers closed: reopen so future
			 * `echo ... > fifo` batches keep arriving. */
			int nfd = open(d->fifo_path, O_RDONLY | O_NONBLOCK);
			if (nfd >= 0) {
				dup2(nfd, fd);
				close(nfd);
			}
			return 1;
		}
		len += (size_t)n;
		buf[len] = '\0';
		for (;;) {
			char *nl = strchr(buf, '\n');
			char line[LINE_MAX];
			size_t ll;
			if (!nl)
				break;
			ll = (size_t)(nl - buf);
			if (ll >= sizeof(line))
				ll = sizeof(line) - 1;
			memcpy(line, buf, ll);
			line[ll] = '\0';
			memmove(buf, nl + 1, len - ll);
			len -= ll + 1;
			buf[len] = '\0';
			if (drive_run_line(d, line) < 0)
				drive_log("command failed: %s", line);
			if (d->quit)
				return 1;
		}
	}
}

static void
drive_compositor_destroy(struct wl_listener *listener, void *data)
{
	struct seat_drive *d =
		wl_container_of(listener, d, destroy_listener);
	(void)data;

	drive_log("compositor destroy, cleaning up");
	if (d->fifo_source)
		wl_event_source_remove(d->fifo_source);
	if (d->fifo_fd >= 0)
		close(d->fifo_fd);
	if (d->keyboard_inited)
		weston_seat_release_keyboard(&d->seat);
	if (d->pointer_inited)
		weston_seat_release_pointer(&d->seat);
	weston_seat_release(&d->seat);
	free(d);
}

WL_EXPORT int
wet_module_init(struct weston_compositor *ec, int *argc, char *argv[])
{
	struct seat_drive *d;
	struct wl_event_loop *loop;
	const char *fifo;

	(void)argc;
	(void)argv;
	fifo = getenv("SEAT_DRIVE_FIFO");
	if (!fifo || !fifo[0]) {
		fprintf(stderr, "SEATDRIVE FATAL: SEAT_DRIVE_FIFO not set\n");
		return -1;
	}
	d = calloc(1, sizeof *d);
	if (!d)
		return -1;
	d->ec = ec;
	d->fifo_fd = -1;
	snprintf(d->fifo_path, sizeof(d->fifo_path), "%s", fifo);

	weston_seat_init(&d->seat, ec, SEAT_NAME);
	if (weston_seat_init_pointer(&d->seat) < 0) {
		fprintf(stderr, "SEATDRIVE FATAL: pointer init failed\n");
		free(d);
		return -1;
	}
	d->pointer_inited = true;
	/* NULL keymap: same as weston-test device_add(keyboard). */
	if (weston_seat_init_keyboard(&d->seat, NULL) < 0) {
		fprintf(stderr, "SEATDRIVE FATAL: keyboard init failed\n");
		weston_seat_release_pointer(&d->seat);
		weston_seat_release(&d->seat);
		free(d);
		return -1;
	}
	d->keyboard_inited = true;

	d->fifo_fd = open(d->fifo_path, O_RDONLY | O_NONBLOCK);
	if (d->fifo_fd < 0) {
		fprintf(stderr, "SEATDRIVE FATAL: open fifo %s: %s\n",
			d->fifo_path, strerror(errno));
		weston_seat_release_keyboard(&d->seat);
		weston_seat_release_pointer(&d->seat);
		weston_seat_release(&d->seat);
		free(d);
		return -1;
	}
	loop = wl_display_get_event_loop(ec->wl_display);
	d->fifo_source =
		wl_event_loop_add_fd(loop, d->fifo_fd, WL_EVENT_READABLE,
				     drive_fifo_cb, d);
	if (!d->fifo_source) {
		fprintf(stderr, "SEATDRIVE FATAL: add_fd failed\n");
		close(d->fifo_fd);
		weston_seat_release_keyboard(&d->seat);
		weston_seat_release_pointer(&d->seat);
		weston_seat_release(&d->seat);
		free(d);
		return -1;
	}
	d->destroy_listener.notify = drive_compositor_destroy;
	if (!weston_compositor_add_destroy_listener_once(ec,
							 &d->destroy_listener,
							 drive_compositor_destroy)) {
		fprintf(stderr, "SEATDRIVE FATAL: destroy listener failed\n");
		wl_event_source_remove(d->fifo_source);
		close(d->fifo_fd);
		weston_seat_release_keyboard(&d->seat);
		weston_seat_release_pointer(&d->seat);
		weston_seat_release(&d->seat);
		free(d);
		return 0;
	}
	drive_log("loaded, seat=%s fifo=%s", SEAT_NAME, d->fifo_path);
	return 0;
}
