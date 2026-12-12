#define _GNU_SOURCE
#include "cp_frame.h"
#include <assert.h>
#include <sys/wait.h>

int main(int argc, char **argv)
{
    const char *path = argv[1];
    char *converted = strdup(path + 2);
    if (!strncmp(path, "Z:", 2)) {
        for (char *at=converted; *at; ++at) if (*at=='\\') *at='/';
        path=converted;
    }
    if (!getenv("CP_FRAME_ONCE")) {
        puts("ordinary");
        return 0;
    }
    int fd=open(path,O_RDONLY|O_CLOEXEC);
    assert(fd>=0);
    struct stat st;
    assert(!fstat(fd,&st));
    void *mapping=mmap(NULL,st.st_size,PROT_READ|PROT_EXEC,MAP_PRIVATE,fd,0);
    assert(mapping!=MAP_FAILED);
    close(fd);
    for (int i=0;i<650;i++) {
        struct frame frame={0};
        if (receive_frame(&frame)) {
            uint32_t image[32*16];
            assert(consume_frame(&frame,image,sizeof(image),32,16,0));
            for (int p=0;p<32*16;p++) assert(image[p]==image[0]);
            printf("frame %06x pid %d\n",image[0],getpid());
            fflush(stdout);
        }
        usleep(10000);
    }
    free(converted);
    return 0;
}
