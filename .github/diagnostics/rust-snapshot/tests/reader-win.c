#include <windows.h>
#include <stdio.h>
#include <stdlib.h>

int main(void)
{
#ifdef DESKTOP
    HWND window=GetDesktopWindow();
    HDC src=GetWindowDC(window);
    const int flip=1;
#else
    HWND window=NULL;
    HDC src=GetDC(NULL);
    const int flip=0;
#endif
    const int w=1280, h=720;
    if (!src || GetSystemMetrics(SM_CXSCREEN)!=w || GetSystemMetrics(SM_CYSCREEN)!=h) return 2;
    BITMAPINFO bi={0};
    bi.bmiHeader.biSize=sizeof(BITMAPINFOHEADER);
    bi.bmiHeader.biWidth=w;
    bi.bmiHeader.biHeight=flip?h:-h;
    bi.bmiHeader.biPlanes=1;
    bi.bmiHeader.biBitCount=32;
    DWORD *image=NULL,*pattern=NULL;
    HBITMAP bmp=CreateDIBSection(src,&bi,DIB_RGB_COLORS,(void**)&image,NULL,0);
    HBITMAP input=CreateDIBSection(src,&bi,DIB_RGB_COLORS,(void**)&pattern,NULL,0);
    HDC dst=CreateCompatibleDC(src), mem=CreateCompatibleDC(src);
    if (!bmp || !input || !dst || !mem) return 3;
    HGDIOBJ old_dst=SelectObject(dst,bmp), old_mem=SelectObject(mem,input);
    for (int i=0;i<w*h;i++) pattern[i]=i%2?0xaabbcc:0x123456;
    if (!BitBlt(dst,0,0,w,h,mem,0,0,SRCCOPY)) return 4;
    GdiFlush();
    for (int i=0;i<w*h;i++) if ((image[i]&0xffffff)!=pattern[i]) return 5;
    if (!getenv("CP_FRAME_ONCE")) {
        puts("ordinary memory OK");
    } else {
        unsigned seen=0;
        puts("PE32 armed"); fflush(stdout);
        for (int n=0;n<420;n++) {
            if (!BitBlt(dst,0,0,w,h,src,0,0,SRCCOPY)) return 6;
            GdiFlush();
            DWORD color=image[0]&0xffffff;
            if (color!=0xffffff) {
                if (color!=0xff0000 && color!=0xff00 && color!=0x112233) return 7;
                for (int i=1;i<w*h;i++) if ((image[i]&0xffffff)!=color) return 8;
                char line[100];
                sprintf(line,"frame %06lx pid %lu",color,GetCurrentProcessId());
                puts(line);
                fflush(stdout);
                seen++;
            }
            if (seen==1 && color==0xff0000) break;
            Sleep(20);
        }
    }
    SelectObject(dst,old_dst);
    SelectObject(mem,old_mem);
    DeleteObject(bmp);
    DeleteObject(input);
    DeleteDC(dst);
    DeleteDC(mem);
    ReleaseDC(window,src);
    return 0;
}
