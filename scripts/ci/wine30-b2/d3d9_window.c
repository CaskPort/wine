/* Standalone diagnostic, exact D3D9 lifetime and visible-window API markers. */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d9.h>
#include <stdio.h>
#include <string.h>

static unsigned iteration;
static const char *mode;
static void mark(const char *phase)
{
    printf("D3D9WIN %s %u %s\n",mode,iteration,phase);
    fflush(stdout);
}
static void fail(const char *phase,unsigned long code)
{
    fprintf(stderr,"D3D9WIN %s %u failure:%s:%lx\n",mode,iteration,phase,code);
    fflush(stderr);
    ExitProcess(1);
}
#define CHECK(x) do { if (!(x)) fail(#x,GetLastError()); } while (0)
#define HR(x) do { HRESULT hr=(x); if (FAILED(hr)) fail(#x,(unsigned long)hr); } while (0)
static IDirect3DDevice9Ex *create9(HWND hwnd,LUID *luid)
{
    IDirect3D9Ex *d3d=NULL;
    IDirect3DDevice9Ex *dev=NULL;
    D3DPRESENT_PARAMETERS p={0};
    HR(Direct3DCreate9Ex(D3D_SDK_VERSION,&d3d));
    CHECK(IDirect3D9Ex_GetAdapterCount(d3d)>0);
    HR(IDirect3D9Ex_GetAdapterLUID(d3d,0,luid));
    p.SwapEffect=D3DSWAPEFFECT_DISCARD;
    p.hDeviceWindow=hwnd;
    p.Windowed=TRUE;
    HR(IDirect3D9Ex_CreateDeviceEx(d3d,0,D3DDEVTYPE_HAL,hwnd,
       D3DCREATE_HARDWARE_VERTEXPROCESSING,&p,NULL,&dev));
    IDirect3D9Ex_Release(d3d);
    return dev;
}
static void cycle(BOOL one,BOOL two)
{
    HWND hwnd;
    MSG msg;
    LUID luid={0},luid2={0};
    IDirect3DDevice9Ex *d9a=NULL,*d9b=NULL;
    mark("create_window_begin");
    hwnd=CreateWindowW(L"static",NULL,WS_POPUP|WS_VISIBLE,100,100,200,200,NULL,NULL,NULL,NULL);
    CHECK(hwnd);
    mark("create_window_returned");
    mark("drain_begin");
    for (unsigned i=0;;++i)
    {
        mark("peek_begin");
        if (!PeekMessageA(&msg,0,0,0,PM_REMOVE))
        {
            mark("peek_none");
            break;
        }
        mark("peek_message");
        printf("MESSAGE %u %u %04x\n",iteration,i,msg.message);
        fflush(stdout);
        if (i>=256) fail("message_backlog",msg.message);
        mark("dispatch_begin");
        DispatchMessageA(&msg);
        mark("dispatch_end");
    }
    mark("drain_end");
    if (one)
    {
        mark("d3d9_export_begin"); d9a=create9(hwnd,&luid); mark("d3d9_export_end");
    }
    if (two)
    {
        mark("d3d9_import_begin"); d9b=create9(hwnd,&luid2); mark("d3d9_import_end");
        CHECK(luid.HighPart==luid2.HighPart && luid.LowPart==luid2.LowPart);
        mark("d3d9_import_release_begin"); CHECK(IDirect3DDevice9Ex_Release(d9b)==0);
        mark("d3d9_import_release_end");
    }
    if (one)
    {
        mark("d3d9_export_release_begin"); CHECK(IDirect3DDevice9Ex_Release(d9a)==0);
        mark("d3d9_export_release_end");
    }
    mark("destroy_window_begin"); CHECK(DestroyWindow(hwnd)); mark("destroy_window_end");
    CHECK(!IsWindow(hwnd));
    mark("cycle_done");
}
int main(int argc,char **argv)
{
    BOOL one,two;
    if (argc!=2) return 2;
    mode=argv[1];
    two=!strcmp(mode,"d3d9-two");
    one=two||!strcmp(mode,"d3d9-one");
    if (!one&&strcmp(mode,"window-only")) return 2;
    printf("MAIN_TID %lu\n",(unsigned long)GetCurrentThreadId()); fflush(stdout);
    GetDesktopWindow();
    for (iteration=0;iteration<4;iteration++) cycle(one,two);
    mark("all_done");
    return 0;
}
