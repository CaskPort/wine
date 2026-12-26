#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static FILE *out;
static HWND target;
static char command[2048], last[128];
static int ending, background_mode;
static void logmsg(const char *s, unsigned n) { fprintf(out,"%s %u\n",s,n); fflush(out); }
/* Hex encoding keeps class identity unambiguous even for arbitrary windows.
 * Only the exact Win32 desktop identity may justify a nonzero external host. */
static void print_class(HWND hwnd)
{
    char name[256];
    int count=hwnd?GetClassNameA(hwnd,name,sizeof(name)):0;
    if(count<=0){fputc('-',out);return;}
    for(int i=0;i<count;i++)fprintf(out,"%02x",(unsigned)(unsigned char)name[i]);
}
static void probe(HWND h,const char *id,unsigned buttons)
{
    HWND fg=GetForegroundWindow(),desktop=GetDesktopWindow(),shell=GetShellWindow();
    DWORD fg_pid=0,desktop_pid=0;
    DWORD fg_tid=fg?GetWindowThreadProcessId(fg,&fg_pid):0;
    DWORD desktop_tid=desktop?GetWindowThreadProcessId(desktop,&desktop_pid):0;
    fprintf(out,"STATE %s %d %d %u %llu\n",id,GetFocus()==h,fg==h,buttons,(unsigned long long)(uintptr_t)fg);
    fprintf(out,"HOST %s %llu %llu %llu %lu %lu %d %d ",id,
        (unsigned long long)(uintptr_t)fg,(unsigned long long)(uintptr_t)desktop,
        (unsigned long long)(uintptr_t)shell,(unsigned long)fg_pid,(unsigned long)fg_tid,
        !!IsWindow(fg),!!IsWindowVisible(fg));
    print_class(fg);
    fprintf(out," %lu %lu %d ",(unsigned long)desktop_pid,(unsigned long)desktop_tid,!!IsWindowVisible(desktop));
    print_class(desktop);
    fprintf(out," %d\n",GetForegroundWindow()==fg&&GetDesktopWindow()==desktop);
}
static LRESULT CALLBACK wnd(HWND h, UINT m, WPARAM w, LPARAM l)
{
    switch(m) {
    case WM_SETFOCUS: logmsg("FOCUS",1); break;
    case WM_KILLFOCUS: logmsg("FOCUS",0); break;
    case WM_LBUTTONDOWN: case WM_LBUTTONUP: case WM_LBUTTONDBLCLK:
    case WM_RBUTTONDOWN: case WM_RBUTTONUP:
    case WM_MBUTTONDOWN: case WM_MBUTTONUP:
    case WM_XBUTTONDOWN: case WM_XBUTTONUP:
      logmsg("LEGACY",m); if(m==WM_XBUTTONDOWN || m==WM_XBUTTONUP) return TRUE; return 0;
    case WM_MOUSEMOVE: if(w & MK_LBUTTON) logmsg("DRAG",1); return 0;
    case WM_INPUT: {
      RAWINPUT ri; UINT size=sizeof(ri);
      UINT ret=GetRawInputData((HRAWINPUT)l,RID_INPUT,&ri,&size,sizeof(RAWINPUTHEADER));
      if(ret==(UINT)-1 || ret>sizeof(ri)) logmsg("ERROR",1);
      else if(ri.header.dwType==RIM_TYPEMOUSE && ri.data.mouse.usButtonFlags) {
        logmsg("RAW",ri.data.mouse.usButtonFlags);
        logmsg("RAW_CODE",GET_RAWINPUT_CODE_WPARAM(w));
      } else if(ri.header.dwType==RIM_TYPEMOUSE && (ri.data.mouse.lLastX||ri.data.mouse.lLastY)) {
        fprintf(out,"RAW_MOTION %ld %ld %u %u\n",(long)ri.data.mouse.lLastX,(long)ri.data.mouse.lLastY,
                (unsigned)GET_RAWINPUT_CODE_WPARAM(w),(unsigned)ri.data.mouse.usFlags);
        fflush(out);
      }
      break;
    }
    case WM_TIMER: {
      FILE *f=fopen(command,"r"); char s[128];
      if(f) { if(fgets(s,sizeof s,f)) {
        s[strcspn(s,"\r\n")]=0;
        if(strcmp(s,last)) {
          strcpy(last,s);
          if(!strcmp(s,"EXIT")) {
            RAWINPUTDEVICE remove={1,2,RIDEV_REMOVE,NULL};
            logmsg("REMOVE",RegisterRawInputDevices(&remove,1,sizeof(remove))!=FALSE);
            ending=1; DestroyWindow(h);
          } else {
            unsigned buttons=(unsigned)((GetAsyncKeyState(VK_LBUTTON)&0x8000?1:0)|(GetAsyncKeyState(VK_MBUTTON)&0x8000?2:0)|(GetAsyncKeyState(VK_RBUTTON)&0x8000?4:0));
            if(background_mode && !strncmp(s,"PROBE ",6))
              probe(h,s+6,buttons);
            else {
              fprintf(out,"PHASE %s %d %u\n",s,GetFocus()==h,buttons);
              if(background_mode)fprintf(out,"FOREGROUND %s %d\n",s,GetForegroundWindow()==h);
            }
            fflush(out);
          }
        }
      } fclose(f); }
      return 0;
    }
    case WM_DESTROY: logmsg("DESTROY",ending); PostQuitMessage(0); return 0;
    }
    return DefWindowProcA(h,m,w,l);
}
int main(int argc,char **argv)
{
    WNDCLASSA wc={0}; RAWINPUTDEVICE rid={1,2,0,NULL}; MSG msg;
    if(argc!=5 || strlen(argv[2])>=sizeof(command)) return 2;
    strcpy(command,argv[2]); out=fopen(argv[1],"w"); if(!out) return 3;
    wc.style=CS_DBLCLKS; wc.lpfnWndProc=wnd; wc.hInstance=GetModuleHandleA(NULL); wc.lpszClassName="Proton18InputProbe";
    wc.hCursor=LoadCursor(NULL,IDC_ARROW);
    if(!RegisterClassA(&wc)) return 4;
    target=CreateWindowExA(0,wc.lpszClassName,argv[4],WS_OVERLAPPEDWINDOW|WS_VISIBLE,100,100,480,320,NULL,NULL,wc.hInstance,NULL);
    if(!target) return 5;
    if(!strcmp(argv[3],"nolegacy")) rid.dwFlags=RIDEV_NOLEGACY;
    else if(!strcmp(argv[3],"inputsink")) rid.dwFlags=RIDEV_INPUTSINK;
    else if(strcmp(argv[3],"default") && strcmp(argv[3],"bgdefault")) return 6;
    background_mode=!strcmp(argv[3],"inputsink") || !strcmp(argv[3],"bgdefault");
    rid.hwndTarget=target;
    if(!RegisterRawInputDevices(&rid,1,sizeof(rid))) {logmsg("ERROR",2); return 7;}
    logmsg("REGISTER",rid.dwFlags);
    if(!SetTimer(target,1,50,NULL)) return 8;
    fprintf(out,"HWND %llu\n",(unsigned long long)(uintptr_t)target); logmsg("PID",GetCurrentProcessId());
    logmsg("READY",sizeof(void*)*8);
    int k; while((k=GetMessageA(&msg,NULL,0,0))>0) {TranslateMessage(&msg);DispatchMessageA(&msg);}
    logmsg("EXIT",k==0 && ending); fclose(out); return k==0 && ending?0:9;
}
