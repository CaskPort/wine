#include "pattern.h"
int main(void){
    HWND hwnd=GetDesktopWindow();
    HDC src=GetWindowDC(hwnd);
    if(!src)return 2;
    int rc=verify(src,1);
    ReleaseDC(hwnd,src);
    return rc;
}
