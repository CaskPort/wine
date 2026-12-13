#include <windows.h>
#include <stdint.h>
#include <stdio.h>

static DWORD WINAPI check(void *parent)
{
    NT_TIB *t = (NT_TIB *)NtCurrentTeb();
    uintptr_t sp = (uintptr_t)&t;
    return !t || t == parent || t->Self != t || sp <= (uintptr_t)t->StackLimit ||
           sp >= (uintptr_t)t->StackBase;
}

int main(void)
{
    BOOL wow = TRUE;
    DWORD ret;
    HANDLE h;
    fprintf(stderr, "PE: main\n"); fflush(stderr);
    if (sizeof(void *) != 4 || !IsWow64Process(GetCurrentProcess(), &wow) || wow || check(NULL)) return 2;
    h = CreateThread(NULL, 0, check, NtCurrentTeb(), 0, NULL);
    if (!h || WaitForSingleObject(h, 10000) != WAIT_OBJECT_0 ||
        !GetExitCodeThread(h, &ret) || ret) return 3;
    CloseHandle(h);
    fprintf(stderr, "PE: worker passed\n"); fflush(stderr);
    puts("READY");
    fflush(stdout);
    return getchar() == 'Y' ? 0 : 4;
}
