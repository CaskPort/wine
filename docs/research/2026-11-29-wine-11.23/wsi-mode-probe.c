#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <stdio.h>

static unsigned resize_notices, clicks;
static LRESULT CALLBACK wndproc(HWND w, UINT m, WPARAM wp, LPARAM lp)
{
    if(m == WM_DISPLAYCHANGE) {
        ++resize_notices;
        printf("DISPLAYCHANGE bpp=%u size=%ux%u\n",(unsigned)wp,LOWORD(lp),HIWORD(lp));
    }
    if(m == WM_LBUTTONDOWN) {
        POINT p = {GET_X_LPARAM(lp),GET_Y_LPARAM(lp)};
        ClientToScreen(w,&p);
        ++clicks;
        printf("CLICK win=%ld,%ld\n",p.x,p.y);
    }
    return DefWindowProcA(w,m,wp,lp);
}
static void pump(unsigned ms)
{
    DWORD start=GetTickCount();
    while(GetTickCount()-start<ms) {
        MSG m;
        while(PeekMessageA(&m,0,0,0,PM_REMOVE)) DispatchMessageA(&m);
        Sleep(10);
    }
}
static BOOL cur(DEVMODEA *m) {
    *m = (DEVMODEA){.dmSize=sizeof(*m)};
    return EnumDisplaySettingsA(NULL,ENUM_CURRENT_SETTINGS,m);
}
static BOOL same(DEVMODEA *a, DEVMODEA *b) {
    return a->dmPelsWidth==b->dmPelsWidth && a->dmPelsHeight==b->dmPelsHeight;
}
int main(void)
{
    WNDCLASSA c={.lpfnWndProc=wndproc,.hInstance=GetModuleHandleA(NULL),.lpszClassName="DotModes"};
    DEVMODEA original, selected, m, now;
    HWND w;
    unsigned i, found=0, is_selected=0, restored=0, change_notices;
    LONG rc, restore_rc;
    setvbuf(stdout,NULL,_IONBF,0);
    if(!cur(&original) || !RegisterClassA(&c)) return 10;
    printf("BASE %lux%lu@%lu bpp=%lu\n",original.dmPelsWidth,original.dmPelsHeight,original.dmDisplayFrequency,original.dmBitsPerPel);
    w=CreateWindowExA(WS_EX_TOPMOST,"DotModes","Dot modeset probe",WS_POPUP|WS_VISIBLE,0,0,
        original.dmPelsWidth,original.dmPelsHeight,NULL,NULL,c.hInstance,NULL);
    if(!w) return 11;
    for(i=0;;++i) {
        m=(DEVMODEA){.dmSize=sizeof(m)};
        if(!EnumDisplaySettingsA(NULL,i,&m)) break;
        printf("MODE %lux%lu@%lu bpp=%lu\n",m.dmPelsWidth,m.dmPelsHeight,m.dmDisplayFrequency,m.dmBitsPerPel);
        if(!found && m.dmBitsPerPel==original.dmBitsPerPel && !same(&m,&original) &&
            m.dmPelsWidth>=640 && m.dmPelsHeight>=480 &&
            m.dmPelsWidth<=original.dmPelsWidth && m.dmPelsHeight<=original.dmPelsHeight &&
            ChangeDisplaySettingsExA(NULL,&m,0,CDS_TEST,0)==DISP_CHANGE_SUCCESSFUL) {
            selected=m; found=1;
        }
    }
    if(!found) { puts("SKIP no distinct supported smaller mode"); return 77; }
    printf("TARGET %lux%lu\n",selected.dmPelsWidth,selected.dmPelsHeight);
    rc=ChangeDisplaySettingsExA(NULL,&selected,0,CDS_FULLSCREEN,0);
    printf("SET_RC %ld\n",rc);
    pump(500);
    if(cur(&now)) { is_selected=same(&now,&selected); printf("CURRENT %lux%lu\n",now.dmPelsWidth,now.dmPelsHeight); }
    change_notices=resize_notices;
    if(rc==DISP_CHANGE_SUCCESSFUL) {
        SetWindowPos(w,HWND_TOPMOST,0,0,selected.dmPelsWidth,selected.dmPelsHeight,SWP_SHOWWINDOW);
        puts("READY"); pump(6000);
    }
    restore_rc=ChangeDisplaySettingsExA(NULL,&original,0,0,0);
    pump(500);
    if(cur(&now)) { restored=same(&now,&original); printf("RESTORED %lux%lu\n",now.dmPelsWidth,now.dmPelsHeight); }
    printf("SUMMARY selected=%u notices=%u clicks=%u restore_rc=%ld restored=%u\n",is_selected,change_notices,clicks,restore_rc,restored);
    DestroyWindow(w);
    return rc==DISP_CHANGE_SUCCESSFUL && is_selected && change_notices && clicks && !restore_rc && restored ? 0 : 1;
}
