#define WIN32_LEAN_AND_MEAN
#define _WIN32_WINNT 0x0602
#include <windows.h>
#include <windowsx.h>
#include <stdio.h>
static unsigned ups,events;
static BOOL ending,late;
static LRESULT CALLBACK wnd(HWND h,UINT m,WPARAM w,LPARAM l)
{
    if(m==WM_POINTERDOWN||m==WM_POINTERUPDATE||m==WM_POINTERUP||
       m==WM_POINTERENTER||m==WM_POINTERLEAVE) {
        unsigned id=GET_POINTERID_WPARAM(w);
        POINTER_INPUT_TYPE type=PT_POINTER;
        POINTER_INFO info={0};
        BOOL t=GetPointerType(id,&type),i=GetPointerInfo(id,&info);
        RECT r;GetWindowRect(h,&r);
        printf("PTR %u %u %u %d %d %d %u %d %u %u %ld %ld %u %ld %ld %ld %ld\n",
           ++events,m,id,GET_X_LPARAM(l),GET_Y_LPARAM(l),t,(unsigned)type,i,
           (unsigned)info.pointerType,info.pointerId,info.ptPixelLocation.x,info.ptPixelLocation.y,
           (unsigned)info.pointerFlags,r.left,r.top,r.right,r.bottom);fflush(stdout);
        if(m==WM_POINTERUP && ++ups==4)SetTimer(h,1,700,NULL);
        if(ups>=4 && m==WM_POINTERUPDATE)late=TRUE;
        return 0;
    }
    if(m==WM_TIMER && w==1) {
        KillTimer(h,1);ending=TRUE;DestroyWindow(h);return 0;
    }
    if(m==WM_DESTROY){printf("DESTROY %d\n",ending);fflush(stdout);PostQuitMessage(0);return 0;}
    return DefWindowProcW(h,m,w,l);
}
int main(void)
{
    WNDCLASSW wc={0};MSG msg;int rc;
    SetProcessDPIAware();
    wc.lpfnWndProc=wnd;wc.hInstance=GetModuleHandleW(NULL);
    wc.lpszClassName=L"CaskportTouchProbe";wc.hbrBackground=(HBRUSH)(COLOR_WINDOW+1);
    if(!RegisterClassW(&wc))return 2;
    HWND h=CreateWindowExW(0,wc.lpszClassName,L"CASKPORT_TOUCH_TARGET",WS_POPUP|WS_VISIBLE,
        0,0,800,600,NULL,NULL,wc.hInstance,NULL);
    if(!h)return 3;
    printf("SCREEN %d %d %d %d\n",GetSystemMetrics(SM_XVIRTUALSCREEN),GetSystemMetrics(SM_YVIRTUALSCREEN),
        GetSystemMetrics(SM_CXVIRTUALSCREEN),GetSystemMetrics(SM_CYVIRTUALSCREEN));
    printf("READY %u\n",(unsigned)sizeof(void*)*8);fflush(stdout);
    while((rc=GetMessageW(&msg,NULL,0,0))>0){TranslateMessage(&msg);DispatchMessageW(&msg);}
    printf("EXIT %u %u %d %d\n",events,ups,ending,late);fflush(stdout);
    return rc==0&&ending&&ups==4&&!late?0:4;
}
