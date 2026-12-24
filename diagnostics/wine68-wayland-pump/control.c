#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef BOOL (WINAPI *get_message_fn)(MSG *, HWND, UINT, UINT);
static void phase(const char *name, DWORD value)
{
    printf("PHASE %s tid=%04lx value=%08lx\n", name, GetCurrentThreadId(), value);
    fflush(stdout);
}
static LONG WINAPI caught(EXCEPTION_POINTERS *e)
{
    phase("exception", e->ExceptionRecord->ExceptionCode);
    ExitProcess(7);
    return EXCEPTION_CONTINUE_SEARCH;
}
int main(int argc, char **argv)
{
    HMODULE m = GetModuleHandleW(L"win32u.dll");
    get_message_fn get_message = NULL;
    FARPROC f = m ? GetProcAddress(m, "NtUserGetMessage") : NULL;
    MSG msg = {0};
    BOOL r;
    UINT id = WM_APP + 73;
    UINT_PTR timer;
    if (argc != 2 || !f) return 2;
    memcpy(&get_message, &f, sizeof(get_message));
    AddVectoredExceptionHandler(1, caught);
    phase("bits", sizeof(void*) * 8);
    PeekMessageW(&msg, NULL, WM_USER, WM_USER, PM_NOREMOVE);
    if (!PostThreadMessageW(GetCurrentThreadId(), id, 0x1357, 0x2468)) return 3;
    SetLastError(0x5a17d00d);
    phase("posted_begin", 0);
    r = get_message(&msg, NULL, id, id);
    phase("posted_return", (DWORD)r);
    if (r != 1 || msg.message != id || msg.wParam != 0x1357 || msg.lParam != 0x2468) return 4;
    phase("posted_exact", msg.message);
    if (!strcmp(argv[1], "wait"))
    {
        timer = SetTimer(NULL, 0, 120, NULL);
        if (!timer) return 5;
        SetLastError(0x5a17d00d);
        phase("wait_begin", 0);
        r = get_message(&msg, NULL, WM_TIMER, WM_TIMER);
        phase("wait_return", (DWORD)r);
        KillTimer(NULL, timer);
        if (r != 1 || msg.message != WM_TIMER || msg.wParam != timer) return 6;
        phase("timer_exact", msg.message);
        return 0;
    }
    if (strcmp(argv[1], "fault")) return 2;
    if (!PostThreadMessageW(GetCurrentThreadId(), id, 0x1357, 0x2468)) return 3;
    SetLastError(0x5a17d00d);
    phase("fault_begin", 1);
    fprintf(stderr, "CONTROL_BEGIN %04lx\n", GetCurrentThreadId());
    fflush(stderr);
    r = get_message((MSG *)(uintptr_t)1, NULL, id, id);
    fprintf(stderr, "CONTROL_END %04lx\n", GetCurrentThreadId());
    fflush(stderr);
    phase("fault_return", (DWORD)r);
    return (DWORD)r == 0xc0000005 ? 0 : 8;
}
