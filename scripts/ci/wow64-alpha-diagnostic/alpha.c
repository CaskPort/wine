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

enum { FIXTURE_WIDTH = 300, FIXTURE_HEIGHT = 100 };
static HDC plain_source;
static BOOL plain_painted;
static BOOL shm_probe_fixture;

static LRESULT CALLBACK plain_proc(HWND hwnd, UINT message, WPARAM wp, LPARAM lp)
{
    if (message == WM_PAINT)
    {
        PAINTSTRUCT paint;
        HDC target=BeginPaint(hwnd,&paint);
        if (target)
        {
            plain_painted=BitBlt(target,0,0,FIXTURE_WIDTH,FIXTURE_HEIGHT,plain_source,0,0,SRCCOPY);
            EndPaint(hwnd,&paint);
        }
        return 0;
    }
    if (message == WM_TIMER && shm_probe_fixture && wp == 1)
    {
        PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcA(hwnd,message,wp,lp);
}

int main(int argc, char **argv)
{
    BOOL probe_requested = argc == 2 && !strcmp(argv[1], "--plain-framed-shm-probe");
    BOOL plain_framed = probe_requested || (argc == 2 && !strcmp(argv[1], "--plain-framed"));
    BOOL plain = plain_framed || (argc == 2 && !strcmp(argv[1], "--plain"));
    BOOL opaque_layered = argc == 2 && !strcmp(argv[1], "--weston-opaque-layered");
    BOOL weston = plain || opaque_layered || (argc == 2 && !strcmp(argv[1], "--weston"));
    POINT dst = {200,160}, src = {0,0};
    SIZE size = {FIXTURE_WIDTH,FIXTURE_HEIGHT};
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
        if (plain) px[y*size.cx+x]=0xff00ff00u;
        else if (opaque_layered) px[y*size.cx+x]=0xffffff00u;
        else px[y*size.cx+x]=x<100?0x00000000u:x<200?0x80800000u:0xff000000u;
    /* Native Wayland does not expose global window coordinates. Mark the
       top corners with opaque fiducials for outside-the-app pixel capture. */
    if (weston) for (int y=0;y<10;y++) for (int x=0;x<16;x++)
    {
        px[y*size.cx+x]=0xffff00ffu;
        px[y*size.cx+size.cx-16+x]=0xff00ffffu;
    }
    if (plain)
    {
        WNDCLASSA cls={0};
        DWORD style=plain_framed ? WS_OVERLAPPEDWINDOW : WS_POPUP;
        RECT frame={0,0,size.cx,size.cy}, client;
        cls.lpfnWndProc=plain_proc;
        cls.hInstance=GetModuleHandleA(NULL);
        cls.lpszClassName="CaskPlainAlphaControl";
        plain_source=dc;
        stage("plain-register-window");
        if (!RegisterClassA(&cls)) return stage_failed("plain-register-window");
        if (plain_framed && !AdjustWindowRect(&frame,style,FALSE))
            return stage_failed("plain-framed-adjust-window");
        stage("plain-create-window");
        hwnd=CreateWindowExA(0,cls.lpszClassName,"Cask plain opaque control",
                             style,dst.x,dst.y,frame.right-frame.left,frame.bottom-frame.top,
                             NULL,NULL,cls.hInstance,NULL);
        if (!hwnd) return stage_failed("plain-create-window");
        shm_probe_fixture=probe_requested;
        if (shm_probe_fixture)
        {
            char marker[2048];
            FILE *ready;
            DWORD len=GetEnvironmentVariableA("CASK_SHM_PROBE_HANDSHAKE",marker,sizeof(marker));
            if (!len || len >= sizeof(marker) || !(ready=fopen(marker,"wb")))
                return stage_failed("shm-probe-handshake");
            if (fprintf(ready,"CASK_FRAMED %p\n",hwnd) < 0)
            {
                fclose(ready);
                return stage_failed("shm-probe-handshake-write");
            }
            if (fclose(ready) || !SetTimer(hwnd,1,2800,NULL))
                return stage_failed("shm-probe-timer");
        }
        stage("plain-paint-window");
        ShowWindow(hwnd,SW_SHOW);
        UpdateWindow(hwnd);
        if (!plain_painted) return stage_failed("plain-paint-window");
        if (plain_framed && (!GetClientRect(hwnd,&client) ||
            client.right-client.left != size.cx || client.bottom-client.top != size.cy))
            return stage_failed("plain-framed-client-geometry");
        printf("opaque-gdi=1 hwnd=%p bits=%u\n",hwnd,(unsigned)(sizeof(void *)*8));
        puts("visible");
        goto message_loop;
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
message_loop:
    while (GetMessageA(&msg,NULL,0,0)>0) DispatchMessageA(&msg);
    DestroyWindow(hwnd);
    SelectObject(dc,old);
    DeleteObject(bmp);
    DeleteDC(dc);
    return 0;
}
