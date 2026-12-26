#include <stdio.h>
#include <windows.h>
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    printf("HOTPLUG_PE%u_READY\n", (unsigned)(sizeof(void*)*8)); fflush(stdout);
    for (unsigned i=0;i<1200;i++) {
        if (GetFileAttributesA(argv[1]) != INVALID_FILE_ATTRIBUTES) {
            puts("HOTPLUG_PE_EXIT_OK"); return 0;
        }
        Sleep(50);
    }
    return 3;
}
