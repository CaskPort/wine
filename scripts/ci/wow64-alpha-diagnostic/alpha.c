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
static BOOL width_probe_fixture;
static DWORD width_started;
enum { WIDTH_TIMER = 2, WIDTH_HOLD_MS = 6500 };
/* Optional PE64 plain-window diagnostic; not a hardware input fixture. */
enum { POLL_MESSAGE = WM_APP + 47, POLL_COOKIE = 0x4341534b,
       POLL_INTERVAL_MS = 400, POLL_HOLD_MS = 10000 };
static BOOL poll_probe_fixture, poll_bad_message;
static DWORD poll_started, poll_sent, poll_seen;


static void width_event(const char *event, DWORD detail)
{
    fprintf(stderr,"PE_WIDTH_LIFECYCLE event=%s elapsed_ms=%lu detail=%lu\n",
            event,(unsigned long)(GetTickCount()-width_started),(unsigned long)detail);
    fflush(stderr);
}

static int width_message_loop(HWND hwnd)
{
    MSG msg;
    BOOL got;
    unsigned int early_quits=0, trace_seq=0;
    char trace_flag[2];
    BOOL trace=GetEnvironmentVariableA("CASK_WIDTH_QUEUE_SENTINEL",trace_flag,sizeof(trace_flag)) == 1
            && trace_flag[0] == '1';
    DWORD trace_pid=0, trace_tid=0;

    if (trace)
    {
        trace_pid=GetCurrentProcessId();
        trace_tid=GetCurrentThreadId();
    }
    width_event("loop-enter",0);
    for (;;)
    {
        if (GetTickCount()-width_started >= WIDTH_HOLD_MS)
        {
            width_event("hold-deadline",0);
            return 0;
        }
        if (!IsWindow(hwnd) || !IsWindowVisible(hwnd))
        {
            width_event("window-no-longer-visible",0);
            return 2;
        }
        if (trace)
        {
            fprintf(stderr,"PE_QUEUE_BEGIN pid=%08lx tid=%08lx seq=%u tick=%08lx\n",
                    (unsigned long)trace_pid,(unsigned long)trace_tid,++trace_seq,
                    (unsigned long)GetTickCount());
            fflush(stderr);
            SetLastError(0xe000ca5c);
            got=GetMessageA(&msg,NULL,0,0);
            DWORD last_error=GetLastError();
            fprintf(stderr,"PE_QUEUE_END pid=%08lx tid=%08lx seq=%u tick=%08lx result=%d last=%08lx\n",
                    (unsigned long)trace_pid,(unsigned long)trace_tid,trace_seq,
                    (unsigned long)GetTickCount(),(int)got,(unsigned long)last_error);
            fflush(stderr);
            SetLastError(last_error);
        }
        else got=GetMessageA(&msg,NULL,0,0);
        if (got < 0)
        {
            width_event("getmessage-error",GetLastError());
            return 2;
        }
        if (!got)
        {
            width_event("wm-quit",(DWORD)msg.wParam);
            /* This synthetic hold may continue only while the original HWND
               remains mapped. Do not suppress WM_CLOSE or re-show a window. */
            if (++early_quits > 32)
            {
                width_event("too-many-early-quits",early_quits);
                return 2;
            }
            continue;
        }
        if (msg.hwnd == hwnd && msg.message == WM_TIMER && msg.wParam == WIDTH_TIMER)
        {
            width_event("hold-timer",0);
            return 0;
        }
        DispatchMessageA(&msg);
    }
}

static int poll_message_loop(HWND hwnd)
{
    DWORD next = 0, posted = 0;
    MSG msg;
    DWORD elapsed;
    poll_started = GetTickCount();
    puts("PE64_POLL_START");
    for (;;)
    {
        DWORD now = GetTickCount(), waitres;
        elapsed = now - poll_started;
        if (poll_bad_message || !IsWindow(hwnd) || !IsWindowVisible(hwnd)) return 2;
        if (elapsed >= POLL_HOLD_MS) return poll_seen >= 4 && poll_seen == poll_sent ? 0 : 2;
        if (poll_seen != poll_sent && elapsed - posted >= 1000) return 2;
        if (poll_seen == poll_sent && elapsed >= next)
        {
            ++poll_sent;
            if (!PostMessageA(hwnd, POLL_MESSAGE, (WPARAM)poll_sent, POLL_COOKIE)) return 2;
            posted = elapsed;
            next = elapsed + POLL_INTERVAL_MS;
        }
        /* A bounded drain, so a busy queue cannot bypass the deadline. A
           FALSE PeekMessage is not a success witness; only our WndProc is. */
        for (unsigned int i = 0; i < 256 && PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE); ++i)
        {
            if (msg.message == WM_QUIT) return 2;
            TranslateMessage(&msg);
            DispatchMessageA(&msg);
        }
        waitres = MsgWaitForMultipleObjects(0, NULL, FALSE, 40, QS_ALLINPUT);
        if (waitres != WAIT_OBJECT_0 && waitres != WAIT_TIMEOUT) return 2;
    }
}

static BOOL poll_dispatch_private(UINT message, WPARAM wp, LPARAM lp)
{
    if (poll_probe_fixture && message == POLL_MESSAGE)
    {
        if (lp != POLL_COOKIE || wp != (WPARAM)poll_sent || wp != (WPARAM)(poll_seen + 1))
            poll_bad_message = TRUE;
        else
        {
            poll_seen++;
            printf("PE64_POLL_DISPATCH seq=%lu elapsed_ms=%lu\n", (unsigned long)poll_seen,
                   (unsigned long)(GetTickCount() - poll_started));
        }
        return TRUE;
    }
    return FALSE;
}

static LRESULT CALLBACK layered_poll_proc(HWND hwnd, UINT message, WPARAM wp, LPARAM lp)
{
    if (poll_dispatch_private(message,wp,lp)) return 0;
    return DefWindowProcA(hwnd,message,wp,lp);
}

static LRESULT CALLBACK plain_proc(HWND hwnd, UINT message, WPARAM wp, LPARAM lp)
{
    if (poll_dispatch_private(message,wp,lp)) return 0;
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
    if (width_probe_fixture)
    {
        if (message == WM_CLOSE) width_event("wm-close",0);
        if (message == WM_DESTROY) width_event("wm-destroy",0);
        if (message == WM_SHOWWINDOW) width_event("wm-showwindow",(DWORD)!!wp);
    }
    return DefWindowProcA(hwnd,message,wp,lp);
}

int main(int argc, char **argv)
{
    BOOL probe_requested = argc == 2 && !strcmp(argv[1], "--plain-framed-shm-probe");
    BOOL width_requested = argc == 2 && !strcmp(argv[1], "--plain-framed-width-probe");
    BOOL poll_requested = argc == 2 && !strcmp(argv[1], "--plain-framed-pe64-poll");
    BOOL plain_framed = probe_requested || width_requested || poll_requested ||
                        (argc == 2 && !strcmp(argv[1], "--plain-framed"));
    BOOL plain = plain_framed || (argc == 2 && !strcmp(argv[1], "--plain"));
    BOOL poll_layer_opaque = argc == 2 && !strcmp(argv[1], "--layered-opaque-pe64-poll");
    BOOL poll_layer_alpha = argc == 2 && !strcmp(argv[1], "--layered-alpha-pe64-poll");
    BOOL poll_layered = poll_layer_opaque || poll_layer_alpha;
    BOOL opaque_layered = poll_layer_opaque || (argc == 2 && !strcmp(argv[1], "--weston-opaque-layered"));
    BOOL weston = plain || opaque_layered || poll_layer_alpha || (argc == 2 && !strcmp(argv[1], "--weston"));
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
    int width_exit=0;
    setvbuf(stdout,NULL,_IONBF,0);
    if ((poll_requested || poll_layered) && sizeof(void *) != 8) return stage_failed("poll-requires-pe64");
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
        width_probe_fixture=width_requested;
        poll_probe_fixture=poll_requested;
        if (width_probe_fixture) width_started=GetTickCount();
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
        if (width_probe_fixture)
        {
            width_started=GetTickCount();
            if (!SetTimer(hwnd,WIDTH_TIMER,WIDTH_HOLD_MS,NULL))
            {
                width_event("set-timer-error",GetLastError());
                return 2;
            }
        }
        printf("opaque-gdi=1 hwnd=%p bits=%u\n",hwnd,(unsigned)(sizeof(void *)*8));
        puts("visible");
        goto message_loop;
    }
    stage("layered-create-window");
    if (poll_layered)
    {
        WNDCLASSA cls={0};
        const char *title=poll_layer_opaque ? "Cask layered opaque PE64 control" : "Cask layered alpha PE64 control";
        cls.lpfnWndProc=layered_poll_proc;
        cls.hInstance=GetModuleHandleA(NULL);
        cls.lpszClassName="CaskLayeredPE64Poll";
        if (!RegisterClassA(&cls)) return stage_failed("layered-poll-register-window");
        poll_probe_fixture=TRUE;
        hwnd=CreateWindowExA(WS_EX_LAYERED|WS_EX_TOOLWINDOW,cls.lpszClassName,title,
                             WS_POPUP,dst.x,dst.y,size.cx,size.cy,NULL,NULL,cls.hInstance,NULL);
    }
    else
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
    if (poll_layered)
    {
        if (!(GetWindowLongA(hwnd,GWL_EXSTYLE) & WS_EX_LAYERED))
            return stage_failed("layered-poll-style");
        printf("PE64_LAYERED_SUBMIT mode=%s hwnd=%p api=ULW_ALPHA layered=1 bits=64\n",
               poll_layer_opaque ? "opaque" : "alpha",hwnd);
    }
    stage("layered-show-window");
    ShowWindow(hwnd,SW_SHOWNOACTIVATE);
    SetWindowPos(hwnd,HWND_TOPMOST,0,0,0,0,SWP_NOMOVE|SWP_NOSIZE|SWP_NOACTIVATE);
    puts("visible");
message_loop:
    if (width_probe_fixture)
    {
        width_exit=width_message_loop(hwnd);
        KillTimer(hwnd,WIDTH_TIMER);
        width_event("fixture-destroy-begins",width_exit);
    }
    else if (poll_probe_fixture)
    {
        width_exit=poll_message_loop(hwnd);
        puts(width_exit ? "PE64_POLL_END status=error" : "PE64_POLL_END status=deadline");
    }
    else while (GetMessageA(&msg,NULL,0,0)>0) DispatchMessageA(&msg);
    DestroyWindow(hwnd);
    SelectObject(dc,old);
    DeleteObject(bmp);
    DeleteDC(dc);
    return width_exit;
}
