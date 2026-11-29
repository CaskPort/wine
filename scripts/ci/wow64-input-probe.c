#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

static void report(const char *kind, unsigned value)
{
    printf("%s:%u\n", kind, value);
    fflush(stdout);
}

static LRESULT CALLBACK window_proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam)
{
    switch (message)
    {
        case WM_KEYDOWN: report("down", (unsigned)wparam); break;
        case WM_KEYUP: report("up", (unsigned)wparam); break;
        case WM_CHAR: report("char", (unsigned)wparam); break;
        case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(hwnd, message, wparam, lparam);
}

int main(int argc, char **argv)
{
    HINSTANCE instance = GetModuleHandleW(NULL);
    WNDCLASSW window_class = {0};
    HWND window;
    MSG message;
    int result;

    if (argc == 4 && !strcmp(argv[1], "--overlay-owner"))
    {
        HANDLE event = CreateEventW(NULL, TRUE, FALSE,
            L"__wine_steamclient_GameOverlayActivated");
        if (!event || WaitForSingleObject(event, 0) != WAIT_TIMEOUT) return 2;
        report("owner-ready", 1);
        while (GetFileAttributesA(argv[2]) == INVALID_FILE_ATTRIBUTES) Sleep(25);
        if (!SetEvent(event)) return 2;
        report("overlay-ready", 1);
        while (GetFileAttributesA(argv[3]) == INVALID_FILE_ATTRIBUTES) Sleep(25);
        if (!ResetEvent(event)) return 2;
        report("overlay-reset", 1);
        /* Stay alive so reset is distinct from death or handle closure. */
        for (;;) Sleep(INFINITE);
    }

    window_class.lpfnWndProc = window_proc;
    window_class.hInstance = instance;
    window_class.lpszClassName = L"CaskPortInputSmoke";
    if (!RegisterClassW(&window_class))
    {
        report("register-class-error", GetLastError());
        return 3;
    }
    report("registered-class", 1);
    window = CreateWindowExW(0, window_class.lpszClassName, L"CaskPort input smoke",
        WS_OVERLAPPEDWINDOW | WS_VISIBLE, 50, 50, 400, 250, NULL, NULL, instance, NULL);
    if (!window)
    {
        report("create-window-error", GetLastError());
        return 4;
    }
    report("window-ready", 1);

    while ((result = GetMessageW(&message, NULL, 0, 0)) > 0)
    {
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
    return result < 0 ? 5 : 0;
}
