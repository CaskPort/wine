// Hosted diagnostic: real native seat input, explicit TrackMouseEvent control.
// Never uses SendInput, cursor warps, or user interaction.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static HWND parent_window;
static volatile LONG command_seq[3];
static BOOL capture_on_down[3];
static CRITICAL_SECTION output_lock;

static void emit(const char *name,int target,HWND h,unsigned long value=0,long x=0,long y=0,
                 HWND tracked=nullptr)
{
    EnterCriticalSection(&output_lock);
    printf("%s %d %lu %lu %llu %lu %ld %ld %llu\n",name,target,GetTickCount(),
           GetCurrentThreadId(),(unsigned long long)(uintptr_t)h,value,x,y,
           (unsigned long long)(uintptr_t)tracked);
    fflush(stdout);
    LeaveCriticalSection(&output_lock);
}
static TRACKMOUSEEVENT query(int tag,HWND h)
{
    TRACKMOUSEEVENT t={sizeof(t),TME_QUERY,h,0};
    if (!TrackMouseEvent(&t)) { emit("query_error",tag,h,GetLastError()); t.dwFlags=0; t.hwndTrack=nullptr; }
    emit("query",tag,h,t.dwFlags,0,0,t.hwndTrack);
    return t;
}
static void command(int tag,HWND h)
{
    char path[16],op[32];
    unsigned seq, value=0, delay=0;
    snprintf(path,sizeof(path),"cmd%d",tag);
    FILE *f=fopen(path,"r");
    if (!f) return;
    int n=fscanf(f,"%u %31s %u %u",&seq,op,&value,&delay);
    fclose(f);
    if (n<2 || seq<=(unsigned)command_seq[tag])return;
    command_seq[tag]=seq;
    if (!strcmp(op,"arm"))
    {
        TRACKMOUSEEVENT t={sizeof(t),value,h,delay};
        BOOL ok=TrackMouseEvent(&t);
        emit(ok?"armed":"arm_error",tag,h,seq,value,delay);
        query(tag,h);
    }
    else if (!strcmp(op,"cancel"))
    {
        TRACKMOUSEEVENT t=query(tag,h);
        if(t.hwndTrack && (t.dwFlags&(TME_LEAVE|TME_HOVER)))
        {
            t.dwFlags|=TME_CANCEL;
            if(!TrackMouseEvent(&t))emit("cancel_error",tag,h,GetLastError());
        }
        query(tag,h);
    }
    else if (!strcmp(op,"query")) query(tag,h);
    else if (!strcmp(op,"point"))
    {
        POINT p;
        if(GetCursorPos(&p))
        {
            HWND target=WindowFromPoint(p);
            emit("point",tag,h,GetWindowThreadProcessId(target,nullptr),p.x,p.y,target);
            emit("foreground",tag,h,0,0,0,GetForegroundWindow());
        }
        else emit("point_error",tag,h,GetLastError());
    }
    else if (!strcmp(op,"block"))
    {
        emit("blocked",tag,h,seq,value);
        Sleep(value);
        emit("unblocked",tag,h,seq,value);
    }
    else if (!strcmp(op,"capture"))
    {
        capture_on_down[tag]=!!value;
        emit("capture_enabled",tag,h,seq,value);
    }
    else if (!strcmp(op,"quit") && tag==0) PostQuitMessage(0);
    else emit("command_error",tag,h,seq);
    emit("ack",tag,h,seq);
}
static LRESULT CALLBACK window_proc(HWND h,UINT msg,WPARAM wp,LPARAM lp)
{
    if(msg==WM_NCCREATE)
    {
        const CREATESTRUCTW *cs=(const CREATESTRUCTW*)lp;
        SetWindowLongPtrW(h,GWLP_USERDATA,(LONG_PTR)cs->lpCreateParams);
    }
    const int tag=(int)GetWindowLongPtrW(h,GWLP_USERDATA);
    switch(msg)
    {
    case WM_CREATE:
        if(!SetTimer(h,1,25,nullptr))return -1;
        return 0;
    case WM_TIMER:
        command(tag,h);
        return 0;
    case WM_MOUSEMOVE: emit("move",tag,h,(unsigned long)wp,GET_X_LPARAM(lp),GET_Y_LPARAM(lp));return 0;
    case WM_NCMOUSEMOVE: emit("ncmove",tag,h,(unsigned long)wp,GET_X_LPARAM(lp),GET_Y_LPARAM(lp));break;
    case WM_MOUSELEAVE: emit("leave",tag,h);return 0;
    case WM_NCMOUSELEAVE: emit("ncleave",tag,h);return 0;
    case WM_MOUSEHOVER: emit("hover",tag,h,(unsigned long)wp);return 0;
    case WM_NCMOUSEHOVER: emit("nchover",tag,h,(unsigned long)wp);return 0;
    case WM_LBUTTONDOWN:
        emit("down",tag,h,(unsigned long)wp);
        if(capture_on_down[tag]) { SetCapture(h);emit("capture",tag,h,GetCapture()==h); }
        return 0;
    case WM_LBUTTONUP:
        emit("up",tag,h,(unsigned long)wp);
        if(GetCapture()==h)ReleaseCapture();
        return 0;
    case WM_CAPTURECHANGED:emit("capture_changed",tag,h,0,0,0,(HWND)lp);return 0;
    case WM_PAINT:
    {
        PAINTSTRUCT ps;
        HDC dc=BeginPaint(h,&ps);
        HBRUSH brush=CreateSolidBrush(tag==1? RGB(50,180,180):tag==2? RGB(180,90,90):RGB(220,220,220));
        FillRect(dc,&ps.rcPaint,brush);DeleteObject(brush);
        EndPaint(h,&ps);return 0;
    }
    case WM_DESTROY:
        KillTimer(h,1);
        if(tag==0 || tag==2)PostQuitMessage(0);
        return 0;
    }
    return DefWindowProcW(h,msg,wp,lp);
}
static HWND child(int tag,HWND parent,int x)
{
    HWND h=CreateWindowExW(0,L"CaskTrackingObserver",L"",WS_CHILD|WS_VISIBLE,
       x,120,180,140,parent,(HMENU)(intptr_t)tag,GetModuleHandleW(nullptr),(void*)(intptr_t)tag);
    if(h)emit("ready",tag,h,sizeof(void*)*8,x,120,parent);
    return h;
}
static DWORD WINAPI child_thread(void *parent)
{
    if(!child(2,(HWND)parent,300))return 5;
    MSG m;
    BOOL status;
    while((status=GetMessageW(&m,nullptr,0,0))>0){TranslateMessage(&m);DispatchMessageW(&m);}
    return status<0?6:0;
}
int main()
{
    InitializeCriticalSection(&output_lock);
    WNDCLASSW wc={};
    wc.lpfnWndProc=window_proc;wc.hInstance=GetModuleHandleW(nullptr);
    wc.hCursor=LoadCursorW(nullptr,MAKEINTRESOURCEW(32512));wc.lpszClassName=L"CaskTrackingObserver";
    if(!RegisterClassW(&wc))return 1;
    parent_window=CreateWindowExW(0,wc.lpszClassName,L"CaskTrackingObserver",WS_OVERLAPPEDWINDOW,
        CW_USEDEFAULT,CW_USEDEFAULT,620,420,nullptr,nullptr,wc.hInstance,(void*)0);
    if(!parent_window)return 2;
    ShowWindow(parent_window,SW_SHOWNORMAL);UpdateWindow(parent_window);
    POINT pt={};RECT wr,cr;
    if(!ClientToScreen(parent_window,&pt)||!GetWindowRect(parent_window,&wr)||!GetClientRect(parent_window,&cr))return 3;
    emit("ready",0,parent_window,sizeof(void*)*8,pt.x-wr.left,pt.y-wr.top);
    emit("size",0,parent_window,0,cr.right,cr.bottom);
    if(!child(1,parent_window,40))return 4;
    HANDLE worker=CreateThread(nullptr,0,child_thread,parent_window,0,nullptr);
    if(!worker)return 5;
    CloseHandle(worker);
    MSG m;BOOL status;
    while((status=GetMessageW(&m,nullptr,0,0))>0){TranslateMessage(&m);DispatchMessageW(&m);}
    emit("return",0,parent_window,status<0?1:0);
    return status<0?6:0;
}
