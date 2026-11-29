#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <linux/input-event-codes.h>
#include <linux/uhid.h>
#include <poll.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

/* Vendor-defined collection; no keyboard, mouse or gamepad usages. No input
 * reports are ever sent. BUS_VIRTUAL avoids binding a USB-specific driver. */
static const unsigned char report_descriptor[] = {
    0x06, 0x00, 0xff, /* USAGE_PAGE (Vendor Defined 0xff00) */
    0x09, 0x01, 0xa1, 0x01, /* USAGE 1, COLLECTION Application */
    0x15, 0x00, 0x26, 0xff, 0x00, /* logical range 0..255 */
    0x75, 0x08, 0x95, 0x01, /* one 8-bit field */
    0x09, 0x02, 0x81, 0x02, /* USAGE 2, INPUT Data/Variable/Absolute */
    0xc0
};

enum { PROBE_PASS = 0, PROBE_FAIL = 1, PROBE_UNSUPPORTED = 77, PROBE_SKIP = 78 };
enum { EVENT_TIMEOUT_MS = 1500 };

static long long monotonic_ms(void)
{
    struct timespec ts;

    if (clock_gettime(CLOCK_MONOTONIC, &ts) == -1) return -1;
    return ts.tv_sec * 1000LL + ts.tv_nsec / 1000000;
}

static int wait_event(int fd, unsigned int type, int timeout_ms)
{
    struct pollfd pfd = { .fd = fd, .events = POLLIN };
    long long now = monotonic_ms(), deadline;
    if (now < 0) return -1;
    deadline = now + timeout_ms;

    for (;;)
    {
        struct uhid_event ev = {0};
        ssize_t n;
        int status;

        now = monotonic_ms();
        if (now < 0) return -1;
        if (now >= deadline) { errno = ETIMEDOUT; return -1; }
        status = poll(&pfd, 1, (int)(deadline - now));
        if (status < 0 && errno == EINTR) continue;
        if (status <= 0) { if (!status) errno = ETIMEDOUT; return -1; }
        if (!(pfd.revents & POLLIN)) { errno = EIO; return -1; }
        n = read(fd, &ev, sizeof(ev));
        if (n < 0 && (errno == EAGAIN || errno == EINTR)) continue;
        if (n < 0) return -1;
        if ((size_t)n < sizeof(ev.type)) { errno = EPROTO; return -1; }
        if (ev.type == type) return 0;
        /* Only lifecycle events are expected with the dummy descriptor. A
         * control request should not be treated as successful capability. */
        if (ev.type != UHID_OPEN && ev.type != UHID_CLOSE)
        { errno = EPROTO; return -1; }
    }
}

static int write_event(int fd, const struct uhid_event *ev)
{
    ssize_t n;
    do n = write(fd, ev, sizeof(*ev)); while (n < 0 && errno == EINTR);
    if (n < 0) return -1;
    if ((size_t)n != sizeof(*ev)) { errno = EPROTO; return -1; }
    return 0;
}

static bool unavailable(int e)
{
    return e == ENOENT || e == ENODEV || e == ENXIO || e == EACCES ||
           e == EPERM || e == ENOSYS || e == EOPNOTSUPP || e == ENOTTY;
}

static int result(int status, const char *label, const char *stage, int err)
{
    printf("UHID_PROBE status=%s stage=%s errno=%d\n", label, stage, err);
    return status;
}

int main(int argc, char **argv)
{
    struct uhid_event ev = { .type = UHID_CREATE2 };
    struct stat sb;
    int fd, error;
    const char *failure_stage = NULL;

    if (argc == 1) return result(PROBE_SKIP, "SKIP", "not-requested", 0);
    if (argc != 2 || strcmp(argv[1], "--isolated-runner"))
        return result(PROBE_FAIL, "FAIL", "invalid-arguments", EINVAL);

    fd = open("/dev/uhid", O_RDWR | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0)
    {
        error = errno;
        return unavailable(error) ?
            result(PROBE_UNSUPPORTED, "UNSUPPORTED", "open", error) :
            result(PROBE_FAIL, "FAIL", "open", error);
    }
    if (fstat(fd, &sb) == -1)
    {
        error = errno;
        close(fd);
        return result(PROBE_FAIL, "FAIL", "stat", error);
    }
    if (!S_ISCHR(sb.st_mode))
    {
        close(fd);
        return result(PROBE_FAIL, "FAIL", "not-character-device", ENOTTY);
    }

    memcpy(ev.u.create2.name, "CaskPort UHID capability probe",
           sizeof("CaskPort UHID capability probe"));
    ev.u.create2.bus = BUS_VIRTUAL;
    ev.u.create2.rd_size = sizeof(report_descriptor);
    memcpy(ev.u.create2.rd_data, report_descriptor, sizeof(report_descriptor));
    if (write_event(fd, &ev) == -1)
    {
        error = errno;
        close(fd);
        return unavailable(error) ?
            result(PROBE_UNSUPPORTED, "UNSUPPORTED", "create2", error) :
            result(PROBE_FAIL, "FAIL", "create2", error);
    }

    error = 0;
    if (wait_event(fd, UHID_START, EVENT_TIMEOUT_MS) == -1)
    {
        error = errno;
        failure_stage = "wait-start";
    }

    /* Attempt explicit cleanup even when the start handshake fails. In all
     * cases close the descriptor, which also destroys any surviving device. */
    ev = (struct uhid_event){ .type = UHID_DESTROY };
    if (write_event(fd, &ev) == -1)
    {
        int cleanup_error = errno;
        fprintf(stderr, "UHID_PROBE cleanup_error=destroy errno=%d\n", cleanup_error);
        if (!failure_stage) { error = cleanup_error; failure_stage = "destroy"; }
    }
    else if (!failure_stage && wait_event(fd, UHID_STOP, EVENT_TIMEOUT_MS) == -1)
    {
        error = errno;
        failure_stage = "wait-stop";
    }
    if (close(fd) == -1 && !failure_stage) { error = errno; failure_stage = "close"; }

    return failure_stage ? result(PROBE_FAIL, "FAIL", failure_stage, error) :
        result(PROBE_PASS, "PASS", "start-stop-confirmed", 0);
}
