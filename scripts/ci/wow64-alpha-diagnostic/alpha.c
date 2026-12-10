#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

static void stage(const char *name)
{
    fprintf(stderr,"PE32_STAGE %s\n",name);
    fflush(stderr);
}

static int stage_failed(const char *name)
{
    DWORD error=GetLastError();
    fprintf(stderr,"PE32_FAILURE %s error=%lu\n",name,(unsigned long)error);
    fflush(stderr);
    return 2;
}

int main(int argc, char **argv)
{
    BOOL weston = argc == 2 && !strcmp(argv[1], "--weston");
    POINT dst = {200,160}, src = {0,0};
    SIZE size = {300,100};
    BITMAPINFO bi = {0};
    BLENDFUNCTION blend = {AC_SRC_OVER,0,255,AC_SRC_ALPHA};
    HDC dc;
    DWORD *px = NULL;
    HWND hwnd;
    HBITMAP bmp;
    HGDIOBJ old;
    MSG msg;
    BOOL ok;
    DWORD error;
    setvbuf(stdout,NULL,_IONBF,0);
    stage("main");
    if (argc == 2 && !strcmp(argv[1], "--plain"))
    {
        stage("plain-create-window");
        hwnd=CreateWindowExA(0,"STATIC","Cask plain window control",
                             WS_OVERLAPPEDWINDOW,100,100,240,120,NULL,NULL,GetModuleHandleA(NULL),NULL);
        if (!hwnd) return stage_failed("plain-create-window");
        stage("plain-show-window");
        ShowWindow(hwnd,SW_SHOW);
        puts("plain-visible");
        while (GetMessageA(&msg,NULL,0,0)>0) DispatchMessageA(&msg);
        return 0;
    }
    stage("create-compatible-dc");
    dc=CreateCompatibleDC(NULL);
    bi.bmiHeader.biSize=sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth=size.cx;
    bi.bmiHeader.biHeight=-size.cy;
    bi.bmiHeader.biPlanes=1;
    bi.bmiHeader.biBitCount=32;
    if (!dc) return stage_failed("create-compatible-dc");
    stage("create-dib");
    bmp=CreateDIBSection(dc,&bi,DIB_RGB_COLORS,(void **)&px,NULL,0);
    if (!bmp || !px) return stage_failed("create-dib");
    stage("select-bitmap");
    old=SelectObject(dc,bmp);
    if (!old || old==HGDI_ERROR) return stage_failed("select-bitmap");
    for (int y=0;y<size.cy;y++) for (int x=0;x<size.cx;x++)
        px[y*size.cx+x]=x<100?0x00000000u:x<200?0x80800000u:0xff000000u;
    /* Native Wayland does not expose global window coordinates. Mark the
       top corners with opaque fiducials for outside-the-app pixel capture. */
    if (weston) for (int y=0;y<10;y++) for (int x=0;x<16;x++)
    {
        px[y*size.cx+x]=0xffff00ffu;
        px[y*size.cx+size.cx-16+x]=0xff00ffffu;
    }
    stage("layered-create-window");
    hwnd=CreateWindowExA(WS_EX_LAYERED|WS_EX_TOOLWINDOW,"STATIC","Cask alpha fixture",
                         WS_POPUP,dst.x,dst.y,size.cx,size.cy,NULL,NULL,GetModuleHandleA(NULL),NULL);
    if (!hwnd) return stage_failed("layered-create-window");
    stage("update-layered-window");
    SetLastError(0);
    ok=UpdateLayeredWindow(hwnd,NULL,&dst,&size,dc,&src,0,&blend,ULW_ALPHA);
    error=GetLastError();
    printf("ulw=%d error=%lu hwnd=%p style=%lx bits=%u\n",ok,(unsigned long)error,hwnd,
           (unsigned long)GetWindowLongA(hwnd,GWL_EXSTYLE),(unsigned)(sizeof(void *)*8));
    if (!ok) return 3;
    stage("layered-show-window");
    ShowWindow(hwnd,SW_SHOWNOACTIVATE);
    SetWindowPos(hwnd,HWND_TOPMOST,0,0,0,0,SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE);
    puts("visible");
    while (GetMessageA(&msg,NULL,0,0)>0) DispatchMessageA(&msg);
    DestroyWindow(hwnd);
    SelectObject(dc,old);
    DeleteObject(bmp);
    DeleteDC(dc);
    return 0;
}
