#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>

#ifndef EXPECTED_BITS
#error EXPECTED_BITS must be 32 or 64
#endif

int main(void)
{
    BOOL wow64 = FALSE;
    SYSTEM_INFO native;
    _Static_assert(sizeof(void *) * 8 == EXPECTED_BITS, "incorrect PE target");

    GetNativeSystemInfo(&native);
    if (!IsWow64Process(GetCurrentProcess(), &wow64)) return 2;
    if (native.wProcessorArchitecture != PROCESSOR_ARCHITECTURE_AMD64) return 3;
    if (!!wow64 != (EXPECTED_BITS == 32)) return 4;
    printf("wow64-probe-ok:%d\n", EXPECTED_BITS);
    return 0;
}
