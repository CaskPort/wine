#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef int (*init_fn)(unsigned int);
typedef void (*quit_fn)(void);
int main(int argc, char **argv)
{
    void *handle, *sym;
    Dl_info info;
    if (argc != 3) return 2;
    if (!(handle=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL))) {fprintf(stderr,"dlopen failed: %s\n",dlerror());return 1;}
    if (!strcmp(argv[2],"failed"))
    {
        if (!(sym=dlsym(handle,"caskport_sdl_missing_symbol_control")) ||
            !dladdr(sym,&info) || !strstr(info.dli_fname,"/failed/") ||
            dlsym(handle,"SDL_GetError")) return 1;
        puts("LOADER_NEGATIVE_CONTROL PASS: incomplete private SDL DSO loaded; SDL_GetError absent");
    }
    else if (!strcmp(argv[2],"normal"))
    {
        init_fn init=(init_fn)dlsym(handle,"SDL_Init");
        quit_fn quit=(quit_fn)dlsym(handle,"SDL_Quit");
        if (!init || !quit || !dlsym(handle,"SDL_GetError") || !dladdr((void *)init,&info) ||
            strstr(info.dli_fname,"/failed/")) return 1;
        if (init(0x2000u|0x1000u)<0) {
            const char *(*error)(void)=(void *)dlsym(handle,"SDL_GetError");
            fprintf(stderr,"SDL_Init failed: %s\n",error()); return 1;
        }
        quit();
        puts("LOADER_POSITIVE_CONTROL PASS: real system SDL initialized gamecontroller+haptic");
    }
    else return 2;
    return dlclose(handle)!=0;
}
