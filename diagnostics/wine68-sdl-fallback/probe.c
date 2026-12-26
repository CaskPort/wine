#include <stdio.h>
#include <windows.h>
int main(void)
{
    printf("SDL_WINE_PE%u_STARTED\n",(unsigned)(sizeof(void*)*8));
    fflush(stdout);
    Sleep(1500);
    puts("SDL_WINE_EXIT_OK");
    return 0;
}
