/* Actual disposable app in a named Wine virtual desktop. No shell-close request. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>
#include <stdint.h>
#include <string.h>

static HANDLE report;
static void fail(const char *why)
{
    char b[160];DWORD n;
    int l=snprintf(b,sizeof(b),"CHILD_FAIL %s %lu\n",why,(unsigned long)GetLastError());
    if (report && report!=INVALID_HANDLE_VALUE && l>0 && (size_t)l<sizeof(b))
        WriteFile(report,b,(DWORD)l,&n,NULL);
    ExitProcess(2);
}
static void check(int v,const char *why){if(!v)fail(why);}
static void line(const char *b)
{
    DWORD n,len=(DWORD)strlen(b);
    check(WriteFile(report,b,len,&n,NULL) && n==len && FlushFileBuffers(report),"report write");
}
static LRESULT CALLBACK wndproc(HWND h,UINT m,WPARAM w,LPARAM l)
{
    return DefWindowProcW(h,m,w,l);
}
struct enum_receipt
{
    DWORD owner, child, foreign_pid;
    HWND child_window, foreign_window;
    unsigned count, owner_windows, child_windows, saw_child, foreign_visible, invalid;
};
static BOOL CALLBACK enum_windows(HWND h,LPARAM param)
{
    struct enum_receipt *r=(struct enum_receipt*)param;
    DWORD pid=0;
    r->count++;
    if (r->count>512) return FALSE;
    if (!GetWindowThreadProcessId(h,&pid) || !pid) {r->invalid++;return TRUE;}
    if (pid==r->owner) r->owner_windows++;
    else if (pid==r->child)
    {
        r->child_windows++;
        if (h==r->child_window) r->saw_child++;
    }
    else if (!r->foreign_pid)
    {
        r->foreign_pid=pid;r->foreign_window=h;r->foreign_visible=IsWindowVisible(h)!=0;
    }
    return TRUE;
}
static unsigned inspect_windows(HDESK read_desk,DWORD owner,HWND child_window)
{
    struct enum_receipt r={0};
    char b[256];
    r.owner=owner;r.child=GetCurrentProcessId();r.child_window=child_window;
    SetLastError(ERROR_SUCCESS);
    if (!EnumDesktopWindows(read_desk,enum_windows,(LPARAM)&r))
    {
        DWORD err=GetLastError();
        snprintf(b,sizeof(b),"ENUM_API_FAILURE error=%lu callbacks=%u\n",(unsigned long)err,r.count);
        line(b);SetLastError(err);fail("EnumDesktopWindows explicit read handle");
    }
    if (r.invalid || r.foreign_pid || r.saw_child!=1 || r.count!=r.owner_windows+r.child_windows)
    {
        snprintf(b,sizeof(b),"ENUM_OWNER_FAILURE count=%u owner_windows=%u child_windows=%u saw_child=%u invalid=%u foreign_pid=%lu foreign_window=%llu foreign_visible=%u\n",
                 r.count,r.owner_windows,r.child_windows,r.saw_child,r.invalid,
                 (unsigned long)r.foreign_pid,(unsigned long long)(uintptr_t)r.foreign_window,r.foreign_visible);
        line(b);fail("named desktop window identity");
    }
    return r.count;
}
int wmain(int argc,wchar_t **argv)
{
    HDESK desk,read_desk;HWND desktop,window;DWORD owner=0,app=0,got=0,ms=0;
    WCHAR name[128],image[MAX_PATH],cls[128];DWORD image_len=ARRAYSIZE(image);
    HANDLE manager;WNDCLASSW wc={0};MSG msg;char b[256];unsigned pre_count,post_count;
    check(argc==4,"argc");
    check(wcscmp(argv[1],L"explicit2500")==0 || wcscmp(argv[1],L"explicit0")==0 ||
          wcscmp(argv[1],L"default")==0,"delay argument");
    report=CreateFileW(argv[3],GENERIC_WRITE,FILE_SHARE_READ,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
    check(report!=INVALID_HANDLE_VALUE,"open report");
    desk=GetThreadDesktop(GetCurrentThreadId());
    check(desk && GetUserObjectInformationW(desk,UOI_NAME,name,sizeof(name),&got) &&
          !wcscmp(name,argv[2]),"named desktop");
    /* GetThreadDesktop returns an existing handle, not an explicit read
     * capability. Request the public named desktop READOBJECTS right;
     * distinguish access denial from a foreign callback owner. */
    read_desk=OpenDesktopW(name,0,FALSE,DESKTOP_READOBJECTS);
    check(read_desk!=NULL && read_desk!=desk,"OpenDesktop separate READOBJECTS");
    check(GetUserObjectInformationW(read_desk,UOI_NAME,name,sizeof(name),&got) &&
          !wcscmp(name,argv[2]),"read handle named desktop");
    desktop=GetDesktopWindow();
    check(desktop && IsWindow(desktop) && GetWindowThreadProcessId(desktop,&owner) &&
          owner && owner!=GetCurrentProcessId(),"desktop owner");
    check(GetClassNameW(desktop,cls,ARRAYSIZE(cls)) && !wcscmp(cls,L"#32769"),"desktop class");
    manager=OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION|SYNCHRONIZE,FALSE,owner);
    check(manager && QueryFullProcessImageNameW(manager,0,image,&image_len),"manager image");
    WCHAR *base=wcsrchr(image,L'\\');
    check(base && !lstrcmpiW(base+1,L"explorer.exe") && WaitForSingleObject(manager,0)==WAIT_TIMEOUT,"real explorer alive");
    wc.lpfnWndProc=wndproc;wc.hInstance=GetModuleHandleW(NULL);wc.lpszClassName=L"DotDesktopIdleChild";
    check(RegisterClassW(&wc)!=0,"register app class");
    window=CreateWindowW(wc.lpszClassName,L"Desktop idle witness",WS_OVERLAPPEDWINDOW,
                         40,40,240,160,NULL,NULL,wc.hInstance,NULL);
    check(window && GetWindowThreadProcessId(window,&app) && app==GetCurrentProcessId(),"real child window");
    ShowWindow(window,SW_SHOW);UpdateWindow(window);
    check(IsWindowVisible(window) && IsWindow(desktop),"visible real window");
    pre_count=inspect_windows(read_desk,owner,window);
    if (wcscmp(argv[1],L"default"))
    {
        ms=!wcscmp(argv[1],L"explicit2500")?2500:0;
        check(SetUserObjectInformationW(desk,1000,&ms,sizeof(ms)),"explicit timeout setter");
    }
    snprintf(b,sizeof(b),"DESKTOP_READY %ls %ls %lu %lu %llu %llu %lu %u\n",argv[1],argv[2],
             (unsigned long)GetCurrentProcessId(),(unsigned long)owner,
             (unsigned long long)(uintptr_t)desktop,(unsigned long long)(uintptr_t)window,(unsigned long)ms,pre_count);
    line(b);
    ULONGLONG bound=GetTickCount64()+2000;
    while(GetTickCount64()<bound)
    {
        while(PeekMessageW(&msg,NULL,0,0,PM_REMOVE)){TranslateMessage(&msg);DispatchMessageW(&msg);}
        check(IsWindow(window) && IsWindow(desktop) && WaitForSingleObject(manager,0)==WAIT_TIMEOUT,"manager/window lost while child active");
        Sleep(20);
    }
    post_count=inspect_windows(read_desk,owner,window);
    check(CloseDesktop(read_desk),"close separate read handle");
    check(DestroyWindow(window),"normal window destruction");
    CloseHandle(manager);
    snprintf(b,sizeof(b),"DESKTOP_DONE %lu %u\n",(unsigned long)GetCurrentProcessId(),post_count);line(b);
    CloseHandle(report);
    return 0;
}
