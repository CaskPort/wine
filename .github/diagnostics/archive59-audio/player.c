/* Diagnostic PE program: no alternate audio path and no direct PulseAudio client. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <string.h>

#define RATE 48000
#define FRAMES (3 * RATE)
static unsigned char pcm[FRAMES * 4];

#define CHECK(x) do { MMRESULT result = (x); if (result != MMSYSERR_NOERROR) { \
    fprintf(stderr, "wave_error line=%d status=%u\n", __LINE__, (unsigned)result); return 2; \
} } while (0)

int main(int argc, char **argv)
{
    if (argc != 2 || (strcmp(argv[1], "hold") && strcmp(argv[1], "close"))) return 5;
    FILE *source = fopen("stimulus.pcm", "rb");
    if (!source || fread(pcm, 1, sizeof pcm, source) != sizeof pcm || fgetc(source) != EOF ||
        ferror(source) || fclose(source)) return 1;

    WAVEFORMATEX fmt = { WAVE_FORMAT_PCM, 2, RATE, RATE * 4, 4, 16, 0 };
    HWAVEOUT out = NULL;
    WAVEHDR hdr = {0};
    HANDLE done = CreateEventW(NULL, FALSE, FALSE, NULL);
    if (!done) return 3;
    CHECK(waveOutOpen(&out, WAVE_MAPPER, &fmt, (DWORD_PTR)done, 0, CALLBACK_EVENT));
    hdr.lpData = (LPSTR)pcm;
    hdr.dwBufferLength = sizeof pcm;
    CHECK(waveOutPrepareHeader(out, &hdr, sizeof hdr));
    ResetEvent(done);
    ULONGLONG start = GetTickCount64();
    CHECK(waveOutWrite(out, &hdr, sizeof hdr));
    if (WaitForSingleObject(done, 10000) != WAIT_OBJECT_0 || !(hdr.dwFlags & WHDR_DONE))
        return 4;
    ULONGLONG elapsed = GetTickCount64() - start;
    if (!strcmp(argv[1], "hold")) Sleep(500);
    CHECK(waveOutUnprepareHeader(out, &hdr, sizeof hdr));
    CHECK(waveOutClose(out));
    CloseHandle(done);
    printf("PLAYED PE%u frames=%u ms=%lu mode=%s\n", (unsigned)(sizeof(void*) * 8), FRAMES,
           (unsigned long)elapsed, argv[1]);
    return 0;
}
