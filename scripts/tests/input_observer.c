/* Issue #22 input regression observer (X11/Wayland runtime).
 *
 * Creates a visible window and logs hardware-delivered input messages with
 * timestamps to a file. It NEVER injects input itself: no SendInput,
 * no mouse_event/keybd_event, no PostMessage. Injection comes from outside
 * the Wine client (Xvfb + xdotool on X11, compositor real path on Wayland)
 * and this log is the assert surface.
 */
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

static FILE *g_log;
static DWORD g_start;

static void logline(const char *kind, WPARAM w, LPARAM l)
{
    DWORD now = GetTickCount() - g_start;
    SHORT lb = GetAsyncKeyState(VK_LBUTTON);
    SHORT ka = GetAsyncKeyState('A');
    fprintf(g_log, "%lu %s w=0x%lx l=0x%lx async_LBUTTON=0x%04x async_A=0x%04x\n",
            (unsigned long)now, kind, (unsigned long)w, (unsigned long)l,
            (unsigned short)(USHORT)lb, (unsigned short)(USHORT)ka);
    fflush(g_log);
}

static LRESULT CALLBACK wndproc(HWND hwnd, UINT msg, WPARAM w, LPARAM l)
{
    switch (msg)
    {
    case WM_MOUSEMOVE:   logline("WM_MOUSEMOVE", w, l); break;
    case WM_LBUTTONDOWN: logline("WM_LBUTTONDOWN", w, l); break;
    case WM_LBUTTONUP:   logline("WM_LBUTTONUP", w, l); break;
    case WM_KEYDOWN:     logline("WM_KEYDOWN", w, l); break;
    case WM_KEYUP:       logline("WM_KEYUP", w, l); break;
    case WM_DESTROY:     PostQuitMessage(0); break;
    }
    return DefWindowProcA(hwnd, msg, w, l);
}

int main(int argc, char **argv)
{
    WNDCLASSA wc = {0};
    HWND hwnd;
    MSG msg;
    const char *logpath = "input_observer.log";
    DWORD run_ms = 20000;
    DWORD end;

    if (argc >= 2) logpath = argv[1];
    if (argc >= 3) run_ms = (DWORD)atoi(argv[2]);

    g_log = fopen(logpath, "wb");
    if (!g_log) return 1;

    wc.lpfnWndProc = wndproc;
    wc.hInstance = GetModuleHandleA(NULL);
    wc.lpszClassName = "Issue22InputObserver";
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    wc.hCursor = LoadCursorA(NULL, IDC_ARROW);
    if (!RegisterClassA(&wc)) { fclose(g_log); return 2; }

    hwnd = CreateWindowExA(0, "Issue22InputObserver", "Issue22InputObserver",
                           WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                           100, 100, 400, 300,
                           NULL, NULL, wc.hInstance, NULL);
    if (!hwnd) { fclose(g_log); return 3; }
    ShowWindow(hwnd, SW_SHOW);
    SetForegroundWindow(hwnd);
    UpdateWindow(hwnd);

    g_start = GetTickCount();
    fprintf(g_log, "START hwnd=%p run_ms=%lu\n", hwnd, (unsigned long)run_ms);
    fflush(g_log);

    end = g_start + run_ms;
    for (;;)
    {
        DWORD remain, waitres;
        while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE))
        {
            if (msg.message == WM_QUIT) goto done;
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
        if ((LONG)(GetTickCount() - end) >= 0) break;
        remain = end - GetTickCount();
        waitres = MsgWaitForMultipleObjects(0, NULL, FALSE, remain, QS_ALLINPUT);
        if (waitres == WAIT_TIMEOUT) break;
    }
done:
    fprintf(g_log, "END async_LBUTTON=0x%04x async_A=0x%04x\n",
            (unsigned short)(USHORT)GetAsyncKeyState(VK_LBUTTON),
            (unsigned short)(USHORT)GetAsyncKeyState('A'));
    fclose(g_log);
    return 0;
}
