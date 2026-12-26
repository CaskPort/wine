/* Native libpulse fixed/variable controls: cold and primed S16LE payloads,
 * identical except PA_STREAM_VARIABLE_RATE. No Wine source or library. */
#define _POSIX_C_SOURCE 200809L
#include <pulse/pulseaudio.h>
#include <stdint.h>
#include <inttypes.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RATE 48000
#define PAYLOAD_FRAMES (3 * RATE)
#define MAX_BYTES ((PAYLOAD_FRAMES + RATE / 5) * 4)
static unsigned char pcm[MAX_BYTES];

static uint64_t clock_ms(void)
{
    struct timespec ts;
    if (clock_gettime(CLOCK_MONOTONIC, &ts)) return 0;
    return (uint64_t)ts.tv_sec * 1000 + (uint64_t)ts.tv_nsec / 1000000;
}

static void complete(pa_stream *s, int success, void *data)
{
    (void)s;
    *(int *)data = success ? 1 : -1;
}

static int iterate(pa_mainloop *m)
{
    return pa_mainloop_iterate(m, 1, NULL) >= 0;
}

static int wait_operation(pa_mainloop *m, pa_operation *op, int *done)
{
    int healthy = op != NULL;
    if (!op) return 0;
    while (!*done && pa_operation_get_state(op) == PA_OPERATION_RUNNING)
        if (!iterate(m)) { healthy = 0; break; }
    healthy = healthy && *done == 1;
    pa_operation_unref(op);
    return healthy;
}

int main(int argc, char **argv)
{
    int variable, rc = 1, done = 0;
    FILE *input;
    size_t offset = 0, bytes, prefill_frames;
    uint64_t begin, uncorked, written, drained;
    pa_mainloop *m = NULL;
    pa_context *c = NULL;
    pa_stream *s = NULL;
    pa_sample_spec spec = { PA_SAMPLE_S16LE, RATE, 2 };
    pa_channel_map map;
    pa_buffer_attr attr = { .maxlength = (uint32_t)-1,
                            .tlength = RATE * 4 / 20,
                            .prebuf = 4,
                            .minreq = RATE * 4 / 100,
                            .fragsize = (uint32_t)-1 };
    pa_stream_flags_t flags = PA_STREAM_START_CORKED | PA_STREAM_START_UNMUTED |
                              PA_STREAM_ADJUST_LATENCY | PA_STREAM_DONT_MOVE;
    if (argc != 3 || (strcmp(argv[1],"fixed") && strcmp(argv[1],"variable")) ||
        (strcmp(argv[2],"close") && strcmp(argv[2],"prime"))) return 2;
    bytes = (PAYLOAD_FRAMES + (!strcmp(argv[2],"prime") ? RATE / 5 : 0)) * 4;
    variable = !strcmp(argv[1],"variable");
    if (variable) flags |= PA_STREAM_VARIABLE_RATE;
    if (!(input = fopen("stimulus.pcm", "rb"))) return 2;
    if (fread(pcm, 1, bytes, input) != bytes || fgetc(input) != EOF || ferror(input))
    {
        fclose(input);
        return 2;
    }
    if (fclose(input)) return 2;
    if (!(m = pa_mainloop_new()) ||
        !(c = pa_context_new(pa_mainloop_get_api(m), "audio-native-control"))) goto end;
    if (pa_context_connect(c, NULL, PA_CONTEXT_NOAUTOSPAWN, NULL) < 0) goto end;
    while (pa_context_get_state(c) != PA_CONTEXT_READY)
        if (!PA_CONTEXT_IS_GOOD(pa_context_get_state(c)) || !iterate(m)) goto end;
    if (!pa_channel_map_init_stereo(&map) ||
        !(s = pa_stream_new(c, "edge-control", &spec, &map)) ||
        pa_stream_connect_playback(s, "gate", &attr, flags, NULL, NULL) < 0) goto end;
    while (pa_stream_get_state(s) != PA_STREAM_READY)
        if (!PA_STREAM_IS_GOOD(pa_stream_get_state(s)) || !iterate(m)) goto end;
    /* Same sample spec, input, chunking, prefill, cork and drain for both flags. */
    while (!offset)
    {
        size_t available = pa_stream_writable_size(s);
        if (available == (size_t)-1) goto end;
        available = available / 4 * 4;
        if (available)
        {
            size_t n = available < bytes ? available : bytes;
            if (pa_stream_write(s, pcm, n, NULL, 0, PA_SEEK_RELATIVE) < 0) goto end;
            offset = n;
        }
        else if (!iterate(m)) goto end;
    }
    prefill_frames = offset / 4;
    begin = clock_ms();
    if (!begin || !wait_operation(m, pa_stream_cork(s, 0, complete, &done), &done)) goto end;
    uncorked = clock_ms();
    if (uncorked < begin) goto end;
    while (offset < bytes)
    {
        size_t available = pa_stream_writable_size(s);
        if (available == (size_t)-1 || !PA_STREAM_IS_GOOD(pa_stream_get_state(s))) goto end;
        available = available / 4 * 4;
        if (available)
        {
            size_t remaining = bytes - offset;
            size_t n = available < remaining ? available : remaining;
            if (pa_stream_write(s, pcm + offset, n, NULL, 0, PA_SEEK_RELATIVE) < 0) goto end;
            offset += n;
        }
        else if (!iterate(m)) goto end;
    }
    written = clock_ms();
    done = 0;
    if (written < uncorked || !wait_operation(m, pa_stream_drain(s, complete, &done), &done)) goto end;
    drained = clock_ms();
    if (drained < written) goto end;
    printf("NATIVE_EDGE rate_mode=%s input=%s frames=%zu drained=1 prefill_frames=%zu "
           "uncork_ms=%" PRIu64 " last_write_ms=%" PRIu64 " drain_wait_ms=%" PRIu64
           " total_ms=%" PRIu64 "\n",
           argv[1], argv[2], bytes / 4, prefill_frames, uncorked - begin,
           written - begin, drained - written, drained - begin);
    rc = 0;
end:
    if (s) { pa_stream_disconnect(s); pa_stream_unref(s); }
    if (c) { pa_context_disconnect(c); pa_context_unref(c); }
    if (m) pa_mainloop_free(m);
    return rc;
}
