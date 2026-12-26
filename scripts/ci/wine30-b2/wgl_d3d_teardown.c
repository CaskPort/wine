/* Standalone diagnostic; no user input, no changes to Wine sources. */
#define COBJMACROS
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <GL/gl.h>
#include <d3d9.h>
#include <d3d10.h>
#include <d3d11.h>
#include <dxgi.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static unsigned iteration;
static const char *mode;
static void mark(const char *phase)
{
    printf("WGLD3D %s %u %s\n", mode, iteration, phase);
    fflush(stdout);
}
static void fail(const char *phase, unsigned long code)
{
    fprintf(stderr,"WGLD3D %s %u failure:%s:%lx\n",mode,iteration,phase,code);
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
static IDXGIAdapter *adapter_for_luid(IDXGIFactory1 *factory,LUID luid)
{
    IDXGIAdapter *a=NULL;
    for (UINT i=0; SUCCEEDED(IDXGIFactory1_EnumAdapters(factory,i,&a)); ++i)
    {
        DXGI_ADAPTER_DESC desc;
        HR(IDXGIAdapter_GetDesc(a,&desc));
        if (desc.AdapterLuid.HighPart==luid.HighPart && desc.AdapterLuid.LowPart==luid.LowPart) return a;
        IDXGIAdapter_Release(a);
    }
    fail("adapter LUID mismatch",0);
    return NULL;
}
static void cycle(BOOL gl,BOOL d3d,BOOL all)
{
    PIXELFORMATDESCRIPTOR pfd={.dwFlags=PFD_DRAW_TO_WINDOW,.cColorBits=24,.cRedBits=8};
    HWND hwnd;
    HDC dc=NULL;
    HGLRC rc=NULL;
    MSG msg;
    int fmt;
    LUID luid={0},luid2={0};
    IDirect3DDevice9Ex *d9a=NULL,*d9b=NULL;
    IDXGIFactory1 *factory=NULL;
    IDXGIAdapter *adapter=NULL;
    ID3D10Device *d10a=NULL,*d10b=NULL;
    ID3D11Device *d11a=NULL,*d11b=NULL;
    D3D_FEATURE_LEVEL level=D3D_FEATURE_LEVEL_11_0;
    mark("create_window_begin");
    hwnd=CreateWindowW(L"static",NULL,WS_POPUP|WS_VISIBLE,100,100,200,200,NULL,NULL,NULL,NULL);
    CHECK(hwnd);
    while (PeekMessageA(&msg,0,0,0,PM_REMOVE)) DispatchMessageA(&msg);
    mark("create_window_end");
    if (gl)
    {
        mark("wgl_setup_begin");
        dc=GetWindowDC(hwnd); CHECK(dc);
        fmt=ChoosePixelFormat(dc,&pfd); CHECK(fmt);
        CHECK(SetPixelFormat(dc,fmt,&pfd));
        rc=wglCreateContext(dc); CHECK(rc);
        CHECK(wglMakeCurrent(dc,rc));
        CHECK(glGetString(GL_RENDERER)!=NULL);
        mark("wgl_setup_end");
    }
    if (d3d)
    {
        mark("d3d9_export_begin"); d9a=create9(hwnd,&luid); mark("d3d9_export_end");
        mark("d3d9_import_begin"); d9b=create9(hwnd,&luid2); mark("d3d9_import_end");
        CHECK(luid.HighPart==luid2.HighPart && luid.LowPart==luid2.LowPart);
    }
    if (all)
    {
        mark("dxgi_begin");
        HR(CreateDXGIFactory1(&IID_IDXGIFactory1,(void **)&factory));
        adapter=adapter_for_luid(factory,luid);
        mark("dxgi_end");
        mark("d3d10_begin");
        HR(D3D10CreateDevice(adapter,D3D10_DRIVER_TYPE_HARDWARE,NULL,
             D3D10_CREATE_DEVICE_BGRA_SUPPORT,D3D10_SDK_VERSION,&d10b));
        HR(D3D10CreateDevice(adapter,D3D10_DRIVER_TYPE_HARDWARE,NULL,
             D3D10_CREATE_DEVICE_BGRA_SUPPORT,D3D10_SDK_VERSION,&d10a));
        mark("d3d10_end");
        mark("d3d11_begin");
        HR(D3D11CreateDevice(adapter,D3D_DRIVER_TYPE_UNKNOWN,NULL,0,&level,1,
             D3D11_SDK_VERSION,&d11b,NULL,NULL));
        HR(D3D11CreateDevice(adapter,D3D_DRIVER_TYPE_UNKNOWN,NULL,0,&level,1,
             D3D11_SDK_VERSION,&d11a,NULL,NULL));
        mark("d3d11_end");
        IDXGIAdapter_Release(adapter);
        mark("d3d11_release_begin");
        CHECK(ID3D11Device_Release(d11b)==0); CHECK(ID3D11Device_Release(d11a)==0);
        mark("d3d11_release_end");
        mark("d3d10_release_begin");
        CHECK(ID3D10Device_Release(d10b)==0); CHECK(ID3D10Device_Release(d10a)==0);
        mark("d3d10_release_end");
        mark("dxgi_release_begin"); CHECK(IDXGIFactory1_Release(factory)==0); mark("dxgi_release_end");
    }
    if (d3d)
    {
        mark("d3d9_import_release_begin"); CHECK(IDirect3DDevice9Ex_Release(d9b)==0);
        mark("d3d9_import_release_end");
        mark("d3d9_export_release_begin"); CHECK(IDirect3DDevice9Ex_Release(d9a)==0);
        mark("d3d9_export_release_end");
    }
    if (gl)
    {
        mark("make_current_null_begin"); CHECK(wglMakeCurrent(dc,NULL)); mark("make_current_null_end");
        mark("delete_context_begin"); CHECK(wglDeleteContext(rc)); mark("delete_context_end");
        mark("release_dc_begin"); CHECK(ReleaseDC(hwnd,dc)); mark("release_dc_end");
    }
    mark("destroy_window_begin"); CHECK(DestroyWindow(hwnd)); mark("destroy_window_end");
    CHECK(!IsWindow(hwnd));
    mark("cycle_done");
}
int main(int argc,char **argv)
{
    BOOL gl,d3d,all;
    if (argc!=2) return 2;
    mode=argv[1];
    gl=!strcmp(mode,"gl-only")||!strcmp(mode,"mixed9")||!strcmp(mode,"mixedall");
    d3d=!strcmp(mode,"d3d9-only")||!strcmp(mode,"mixed9")||!strcmp(mode,"mixedall");
    all=!strcmp(mode,"mixedall");
    if (!gl&&!d3d) return 2;
    GetDesktopWindow();
    for (iteration=0;iteration<8;iteration++) cycle(gl,d3d,all);
    mark("all_done");
    return 0;
}
