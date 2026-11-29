#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <string.h>

static int mimic_drain, fullscreen, narrow_clip;
static unsigned downs;
static HWND overlay;

static void show_alpha(HWND owner)
{
    BITMAPINFO bi = {0};
    POINT src = {0,0}, dst = {650,100};
    SIZE size = {192,96};
    BLENDFUNCTION blend = { AC_SRC_OVER, 0, 255, AC_SRC_ALPHA };
    HDC dc = CreateCompatibleDC(NULL);
    DWORD *pixels;
    HBITMAP bmp;
    HGDIOBJ prev;
    BOOL ok;
    int x, y;
    bi.bmiHeader.biSize = sizeof(bi.bmiHeader);
    bi.bmiHeader.biWidth = size.cx;
    bi.bmiHeader.biHeight = -size.cy;
    bi.bmiHeader.biPlanes = 1;
    bi.bmiHeader.biBitCount = 32;
    bi.bmiHeader.biCompression = BI_RGB;
    bmp = CreateDIBSection(dc, &bi, DIB_RGB_COLORS, (void **)&pixels, NULL, 0);
    if (!bmp) return;
    prev = SelectObject(dc,bmp);
    for (y = 0; y < size.cy; ++y) for (x = 0; x < size.cx; ++x)
        pixels[y*size.cx+x] = x < 64 ? 0 : x < 128 ? 0x80800000u : 0xff00ff00u;
    overlay = CreateWindowExA(WS_EX_LAYERED|WS_EX_TOOLWINDOW|WS_EX_NOACTIVATE,
        "STATIC", "Wine alpha probe", WS_POPUP, dst.x,dst.y,size.cx,size.cy,owner,NULL,NULL,NULL);
    SetLastError(0);
    ok = UpdateLayeredWindow(overlay,NULL,&dst,&size,dc,&src,0,&blend,ULW_ALPHA);
    printf("alpha ulw=%d error=%lu overlay=%p\n",ok,(unsigned long)GetLastError(),overlay);
    if (ok) ShowWindow(overlay,SW_SHOWNOACTIVATE);
    SelectObject(dc,prev); DeleteObject(bmp); DeleteDC(dc);
}

static void queue_state(void)
{
    GUITHREADINFO info = { .cbSize = sizeof(info) };
    if (GetGUIThreadInfo(GetCurrentThreadId(),&info))
        printf("queue focus=%p capture=%p menu=%p flags=%08lx\n",
              info.hwndFocus,info.hwndCapture,info.hwndMenuOwner,(unsigned long)info.flags);
}

static LRESULT CALLBACK wndproc(HWND hwnd,UINT msg,WPARAM wp,LPARAM lp)
{
    switch(msg)
    {
    case WM_RBUTTONUP:
    {
        POINT pt;
        HMENU menu=CreatePopupMenu();
        UINT item;
        MSG queued;
        unsigned drained=0;
        GetCursorPos(&pt);
        AppendMenuA(menu, MF_STRING, 1001, "Selection control");
        AppendMenuA(menu, MF_STRING, 1002, "Second item");
        printf("popup-open pos=%ld,%ld\n", (long)pt.x, (long)pt.y);
        item=TrackPopupMenu(menu,TPM_RETURNCMD|TPM_RIGHTBUTTON,pt.x,pt.y,0,hwnd,NULL);
        if (mimic_drain)
            while (PeekMessageA(&queued,NULL,WM_MOUSEMOVE,WM_LBUTTONDBLCLK,PM_REMOVE)) ++drained;
        DestroyMenu(menu);
        printf("popup-return item=%u drained=%u\n",item,drained);
        queue_state();
        return 0;
    }
    case WM_LBUTTONDOWN:
        printf("left-down count=%u pos=%d,%d hwnd=%p\n", ++downs,
              (short)LOWORD(lp),(short)HIWORD(lp),hwnd);
        queue_state();
        return 0;
    case WM_LBUTTONUP:
        printf("left-up count=%u hwnd=%p\n",downs,hwnd);
        return 0;
    case WM_KEYDOWN:
        if (wp==VK_F8 && !overlay) show_alpha(hwnd);
        if (wp==VK_F9) DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        if (overlay) DestroyWindow(overlay);
        if (narrow_clip) ClipCursor(NULL);
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcA(hwnd,msg,wp,lp);
    }
}

int main(int argc,char **argv)
{
    WNDCLASSA cls={0};
    HWND win;
    MSG msg;
    RECT desktop;
    setvbuf(stdout,NULL,_IONBF,0);
    puts("entered-main");
    mimic_drain=1;
    fullscreen=argc>1 && (!strcmp(argv[1],"fullscreen") || !strcmp(argv[1],"narrow-clip"));
    narrow_clip=argc>1 && !strcmp(argv[1],"narrow-clip");
    cls.lpfnWndProc=wndproc;
    cls.hInstance=GetModuleHandleA(NULL);
    cls.hCursor=LoadCursorA(NULL,IDC_ARROW);
    cls.hbrBackground=(HBRUSH)(COLOR_WINDOW+1);
    cls.lpszClassName="WineMenuAlphaProbe";
    if (!RegisterClassA(&cls)) { printf("register-error=%lu\n",GetLastError()); return 2; }
    puts("registered-class");
    GetWindowRect(GetDesktopWindow(), &desktop);
    if (fullscreen)
        win=CreateWindowA(cls.lpszClassName,"Wine fullscreen input probe", WS_POPUP|WS_VISIBLE,
            desktop.left,desktop.top,desktop.right-desktop.left,desktop.bottom-desktop.top,
            NULL,NULL,cls.hInstance,NULL);
    else
        win=CreateWindowA(cls.lpszClassName,"Wine fullscreen input probe",WS_OVERLAPPEDWINDOW|WS_VISIBLE,
            80,80,520,440,NULL,NULL,cls.hInstance,NULL);
    if (!win) { printf("create-window-error=%lu\n",GetLastError()); return 3; }
    puts("created-window");
    SetForegroundWindow(win);
    if (narrow_clip)
    {
        BOOL ok;
        InflateRect(&desktop, -24, -24);
        ok=ClipCursor(&desktop);
        printf("setup-clip ok=%d requested=%ld,%ld,%ld,%ld\n",ok,(long)desktop.left,
            (long)desktop.top,(long)desktop.right,(long)desktop.bottom);
        if (!ok) return 4;
    }
    printf("ready hwnd=%p pointer-bits=%u drain=%d\n",win,(unsigned)(8*sizeof(void *)),mimic_drain);
    while (GetMessageA(&msg,NULL,0,0)>0) { TranslateMessage(&msg); DispatchMessageA(&msg); }
    return 0;
}
