#include <windows.h>
#include <stdio.h>
int main(void){
    HDC src=GetDC(NULL);
    if(!src || GetSystemMetrics(SM_CXSCREEN)!=1280)return 2;
    HDC dst=CreateCompatibleDC(src);
    HBITMAP image=CreateCompatibleBitmap(src,1280,720);
    SelectObject(dst,image);
    if(!BitBlt(dst,0,0,1280,720,src,0,0,SRCCOPY))return 3;
    if(GetPixel(dst,20,20)!=RGB(0,0,0))return 4;
    puts("X11 private pixels OK");
    return 0;
}
