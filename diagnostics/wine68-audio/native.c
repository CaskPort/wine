/* Native libpulse fixed/variable controls: one guarded S16LE payload,
 * identical except PA_STREAM_VARIABLE_RATE. No Wine source or library. */
#include <pulse/pulseaudio.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define RATE 48000
#define LEN ((3 * RATE + 2 * (RATE / 5)) * 4)
static unsigned char pcm[LEN];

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
    size_t offset = 0;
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
    if (argc != 2 || (strcmp(argv[1],"fixed") && strcmp(argv[1],"variable"))) return 2;
    variable = !strcmp(argv[1],"variable");
    if (variable) flags |= PA_STREAM_VARIABLE_RATE;
    if (!(input = fopen("stimulus.pcm", "rb"))) return 2;
    if (fread(pcm, 1, LEN, input) != LEN || fgetc(input) != EOF || ferror(input))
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
        !(s = pa_stream_new(c, "guarded-control", &spec, &map)) ||
        pa_stream_connect_playback(s, "gate", &attr, flags, NULL, NULL) < 0) goto end;
    while (pa_stream_get_state(s) != PA_STREAM_READY)
        if (!PA_STREAM_IS_GOOD(pa_stream_get_state(s)) || !iterate(m)) goto end;
    /* Same sample spec, guard, chunking, prefill, cork and drain in both modes. */
    while (!offset)
    {
        size_t available = pa_stream_writable_size(s);
        if (available == (size_t)-1) goto end;
        available = available / 4 * 4;
        if (available)
        {
            size_t n = available < LEN ? available : LEN;
            if (pa_stream_write(s, pcm, n, NULL, 0, PA_SEEK_RELATIVE) < 0) goto end;
            offset = n;
        }
        else if (!iterate(m)) goto end;
    }
    if (!wait_operation(m, pa_stream_cork(s, 0, complete, &done), &done)) goto end;
    while (offset < LEN)
    {
        size_t available = pa_stream_writable_size(s);
        if (available == (size_t)-1 || !PA_STREAM_IS_GOOD(pa_stream_get_state(s))) goto end;
        available = available / 4 * 4;
        if (available)
        {
            size_t remaining = LEN - offset;
            size_t n = available < remaining ? available : remaining;
            if (pa_stream_write(s, pcm + offset, n, NULL, 0, PA_SEEK_RELATIVE) < 0) goto end;
            offset += n;
        }
        else if (!iterate(m)) goto end;
    }
    done = 0;
    if (!wait_operation(m, pa_stream_drain(s, complete, &done), &done)) goto end;
    printf("NATIVE_GUARD mode=%s frames=%u drained=1\n", argv[1], (unsigned)(LEN / 4));
    rc = 0;
end:
    if (s) { pa_stream_disconnect(s); pa_stream_unref(s); }
    if (c) { pa_context_disconnect(c); pa_context_unref(c); }
    if (m) pa_mainloop_free(m);
    return rc;
}
