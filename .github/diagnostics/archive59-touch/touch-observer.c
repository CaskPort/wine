/* Standalone Win32 observer: no injection, no overlay and no access to the host seat.
 * Compile and execute only on a GitHub-hosted, isolated Wayland test runner.
 * One invocation per controlled drag. No output line by itself means PASS. */
#define _WIN32_WINNT 0x0602
#define WINVER 0x0602
#include <windows.h>
#include <windowsx.h>
#include <stdio.h>

static unsigned sequence;
static unsigned pointer_ups, touch_ups;
static int query_failed;
static const UINT_PTR deadline = 901, settle = 902;

static LRESULT CALLBACK observe(HWND w, UINT m, WPARAM wp, LPARAM lp)
{
    switch (m)
    {
    case WM_POINTERDOWN:
    case WM_POINTERUPDATE:
    case WM_POINTERUP:
    {
        unsigned id = GET_POINTERID_WPARAM(wp);
        POINTER_INPUT_TYPE type = (POINTER_INPUT_TYPE)0;
        BOOL known = GetPointerType(id, &type);
        printf("POINTER %u %s %u %d %d %u %d\n", ++sequence,
               m == WM_POINTERDOWN ? "DOWN" : m == WM_POINTERUP ? "UP" : "MOVE",
               id, GET_X_LPARAM(lp), GET_Y_LPARAM(lp), (unsigned)type, (int)known);
        if (m == WM_POINTERUP) {
            ++pointer_ups;
            if (!SetTimer(w, settle, 500, NULL)) query_failed = 1;
        }
        /* DefWindowProc delivers WM_TOUCH to a registered touch window. */
        break;
    }
    case WM_TOUCH:
    {
        TOUCHINPUT arr[32];
        UINT n = LOWORD(wp);
        HTOUCHINPUT handle = (HTOUCHINPUT)lp;
        if (!n || n > 32 || !GetTouchInputInfo(handle, n, arr, sizeof(arr[0]))) {
            query_failed = 1;
            printf("ERROR touch_query %u %lu\n", n, GetLastError());
        } else {
            for (UINT i = 0; i < n; i++) {
                DWORD flags = arr[i].dwFlags;
                const char *kind = flags & TOUCHEVENTF_UP ? "UP" :
                    flags & TOUCHEVENTF_DOWN ? "DOWN" : "MOVE";
                if (flags & TOUCHEVENTF_UP) ++touch_ups;
                printf("TOUCH %u %s %lu %ld %ld %lu\n", ++sequence, kind,
                       arr[i].dwID, arr[i].x, arr[i].y, flags);
            }
        }
        CloseTouchInputHandle(handle);
        return 0;
    }
    case WM_TIMER:
        if (wp == settle || wp == deadline) {
            printf("END %u %u %s\n", pointer_ups, touch_ups, wp == settle ? "settled" : "timeout");
            PostQuitMessage(wp != settle || query_failed || pointer_ups != 1 || touch_ups != 1 ? 1 : 0);
            return 0;
        }
        break;
    case WM_DESTROY:
        PostQuitMessage(2);
        return 0;
    }
    return DefWindowProcW(w, m, wp, lp);
}

int main(void)
{
    WNDCLASSW cls = {0};
    MSG msg;
    DWORD start;
    HWND w;
    POINT origin = {0,0};
    RECT rc;
    setvbuf(stdout, NULL, _IONBF, 0);
    cls.hInstance = GetModuleHandleW(NULL);
    cls.lpszClassName = L"Wine59.TouchObserver";
    cls.lpfnWndProc = observe;
    cls.hbrBackground = (HBRUSH)(COLOR_WINDOW+1);
    if (!RegisterClassW(&cls)) return 10;
    w = CreateWindowExW(0, cls.lpszClassName, L"Wine59.TouchObserver", WS_POPUP,
                        0, 0, 640, 480, NULL, NULL, cls.hInstance, NULL);
    if (!w || !RegisterTouchWindow(w, 0) || !IsTouchWindow(w, NULL)) return 11;
    ShowWindow(w, SW_SHOW);
    UpdateWindow(w);
    if (!ClientToScreen(w, &origin) || !GetClientRect(w, &rc) || !SetTimer(w, deadline, 20000, NULL))
        return 12;
    printf("READY %u %ld %ld %ld %ld\n", (unsigned)sizeof(void*)*8,
           origin.x, origin.y, rc.right, rc.bottom);
    /* A blocking GetMessageW failed before any controlled touch on the
     * archived candidate. Follow the alpha fixture's bounded polling
     * strategy. A wait result alone never proves dispatch or delivery. */
    start = GetTickCount();
    while (GetTickCount() - start < 21000) {
        for (unsigned i = 0; i < 256 && PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE); ++i) {
            if (msg.message == WM_QUIT) return (int)msg.wParam;
            TranslateMessage(&msg);
            DispatchMessageW(&msg);
        }
        if (MsgWaitForMultipleObjectsEx(0, NULL, 10, QS_ALLINPUT, MWMO_INPUTAVAILABLE) == WAIT_FAILED)
            Sleep(10);
    }
    printf("ERROR dispatch_timeout %lu\n", GetLastError());
    return 14;
}
