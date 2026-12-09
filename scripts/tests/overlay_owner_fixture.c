/* Issue #22 overlay owner fixture.
 *
 * Opens/creates the same named manual-reset event the patched win32u gate
 * probes: "__wine_steamclient_GameOverlayActivated", then SetEvent.
 *
 *   fixture hold <hold_ms>    : SetEvent, sleep, ResetEvent, clean exit.
 *   fixture abandon <hold_ms> : SetEvent, sleep, exit WITHOUT ResetEvent
 *                               (simulates Steam dying while signaled).
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

#define OVERLAY_EVENT "__wine_steamclient_GameOverlayActivated"

static void flog(const char *msg)
{
    const char *path = getenv("FIXTURE_LOG");
    FILE *f;
    if (!path) return;
    f = fopen(path, "ab");
    if (!f) return;
    fprintf(f, "FIXTURE %s\n", msg);
    fclose(f);
}

int main(int argc, char **argv)
{
    HANDLE ev;
    int abandon = 0;
    DWORD hold_ms = 5000;

    FreeConsole(); /* no console window: it would cover the observer and steal focus */

    if (argc >= 2 && !lstrcmpA(argv[1], "abandon")) abandon = 1;
    if (argc >= 3) hold_ms = (DWORD)atoi(argv[2]);

    ev = CreateEventA(NULL, TRUE, FALSE, OVERLAY_EVENT);
    if (!ev)
    {
        printf("FIXTURE create-failed err=%lu\n", GetLastError());
        return 1;
    }
    SetEvent(ev);
    printf("FIXTURE signaled mode=%s hold_ms=%lu\n",
           abandon ? "abandon" : "hold", (unsigned long)hold_ms);
    fflush(stdout);
    flog(abandon ? "signaled abandon" : "signaled hold");
    Sleep(hold_ms);
    if (!abandon)
    {
        ResetEvent(ev);
        printf("FIXTURE reset done\n");
        fflush(stdout);
        flog("reset done");
    }
    else
    {
        printf("FIXTURE abandoning without reset\n");
        fflush(stdout);
        flog("abandoning without reset");
    }
    /* NOTE: no CloseHandle in abandon mode either is fine, but exiting
     * without ResetEvent is the case under test; close cleanly so the
     * object dies with the last handle (open-only probe then fails open).
     */
    CloseHandle(ev);
    return 0;
}
