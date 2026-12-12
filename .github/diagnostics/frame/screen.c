#include "pattern.h"
int main(void){
    HDC src=GetDC(NULL);
    if(!src)return 2;
    int rc=verify(src,0);
    ReleaseDC(NULL,src);
    return rc;
}
