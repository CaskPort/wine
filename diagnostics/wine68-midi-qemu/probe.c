#include <windows.h>
#include <mmsystem.h>
#include <stdio.h>
#include <string.h>
#include "cc.h"

static HANDLE signal_event;
static volatile LONG count, invalid;
static volatile LONG observed;
static void CALLBACK received(HMIDIIN midi, UINT msg, DWORD_PTR instance,
                              DWORD_PTR param, DWORD_PTR time)
{
    (void)midi; (void)instance; (void)time;
    if (msg == MIM_DATA)
    {
        InterlockedExchange(&observed, (LONG)param);
        InterlockedIncrement(&count);
        SetEvent(signal_event);
    }
    else if (msg == MIM_ERROR || msg == MIM_LONGERROR)
    {
        InterlockedIncrement(&invalid);
        SetEvent(signal_event);
    }
}

int main(void)
{
    UINT ou = 0, in = 0, matches_out = 0, matches_in = 0, i;
    HMIDIOUT out = NULL;
    HMIDIIN input = NULL;
    int rc = 6;
    printf("bits=%u\n", (unsigned)(8*sizeof(void *)));
    for (i = 0; i < midiOutGetNumDevs(); ++i)
    {
        MIDIOUTCAPSA cap;
        if (midiOutGetDevCapsA(i, &cap, sizeof(cap)) == MMSYSERR_NOERROR)
        {
            printf("out[%u]=%s\n", i, cap.szPname);
            if (!strcmp(cap.szPname, "CaskMIDI - CaskLoop"))
            { ou = i; matches_out++; }
        }
    }
    for (i = 0; i < midiInGetNumDevs(); ++i)
    {
        MIDIINCAPSA cap;
        if (midiInGetDevCapsA(i, &cap, sizeof(cap)) == MMSYSERR_NOERROR)
        {
            printf("in[%u]=%s\n", i, cap.szPname);
            if (!strcmp(cap.szPname, "CaskMIDI - CaskLoop"))
            { in = i; matches_in++; }
        }
    }
    if (matches_out != 1 || matches_in != 1) return 3;
    signal_event = CreateEventA(NULL, TRUE, FALSE, NULL);
    if (!signal_event) return 4;
    if (midiInOpen(&input, in, (DWORD_PTR)received, 0, CALLBACK_FUNCTION) ||
        midiInStart(input) || midiOutOpen(&out, ou, 0, 0, CALLBACK_NULL) ||
        midiOutShortMsg(out, pack_cc(request[0],request[1],request[2]))) goto done;
    if (WaitForSingleObject(signal_event, 5000) != WAIT_OBJECT_0) goto done;
    Sleep(150);
    printf("observed=%08lx count=%ld invalid=%ld\n", (unsigned long)observed,
           (long)count, (long)invalid);
    rc = (count == 1 && !invalid &&
          observed == (LONG)pack_cc(reply[0],reply[1],reply[2])) ? 0 : 7;
done:
    if (out && midiOutClose(out)) rc = 8;
    if (input && (midiInStop(input) || midiInClose(input))) rc = 8;
    CloseHandle(signal_event);
    if (!rc) puts("WINMM_CC_PASS");
    return rc;
}
