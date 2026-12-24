#define DIRECTINPUT_VERSION 0x0800
#define COBJMACROS
#include <windows.h>
#include <dinput.h>
#include <hidsdi.h>
#include <stdio.h>
#include <wchar.h>
#include <string.h>
#include "fixture.h"

struct enumeration {
    IDirectInput8W *di;
    wchar_t serial[128];
    IDirectInputDevice8W *matched;
    unsigned matches,invalid;
};
static BOOL CALLBACK enum_device(const DIDEVICEINSTANCEW *instance,void *context)
{
    struct enumeration *e=context;
    IDirectInputDevice8W *device=NULL;
    if (FAILED(IDirectInput8_CreateDevice(e->di,&instance->guidInstance,&device,NULL)))
        return DIENUM_CONTINUE;
    DIPROPDWORD id={.diph={sizeof(id),sizeof(id.diph),0,DIPH_DEVICE}};
    HRESULT hr=IDirectInputDevice8_GetProperty(device,DIPROP_VIDPID,&id.diph);
    if (SUCCEEDED(hr)&&id.dwData==(DWORD)MAKELONG(FIXTURE_VID,FIXTURE_PID))
    {
        DIPROPGUIDANDPATH path={.diph={sizeof(path),sizeof(path.diph),0,DIPH_DEVICE}};
        if (FAILED(IDirectInputDevice8_GetProperty(device,DIPROP_GUIDANDPATH,&path.diph)))
            e->invalid++;
        else
        {
            HANDLE hid=CreateFileW(path.wszPath,0,FILE_SHARE_READ|FILE_SHARE_WRITE,
                                   NULL,OPEN_EXISTING,0,NULL);
            HIDD_ATTRIBUTES attrs={.Size=sizeof(attrs)};
            WCHAR serial[128]={0};
            if (hid==INVALID_HANDLE_VALUE) e->invalid++;
            else
            {
                if (!HidD_GetAttributes(hid,&attrs)||attrs.VendorID!=FIXTURE_VID||
                    attrs.ProductID!=FIXTURE_PID||!HidD_GetSerialNumberString(hid,serial,sizeof(serial))||
                    wcscmp(serial,e->serial) || GET_DIDEVICE_TYPE(instance->dwDevType)!=DI8DEVTYPE_GAMEPAD)
                    e->invalid++;
                else
                {
                    ++e->matches;
                    if (!e->matched)
                    {
                        e->matched=device;
                        device=NULL;
                    }
                }
                CloseHandle(hid);
            }
        }
    }
    if (device) IDirectInputDevice8_Release(device);
    return DIENUM_CONTINUE;
}
static int axis_range(IDirectInputDevice8W *device,DWORD offset)
{
    DIPROPRANGE range={.diph={sizeof(range),sizeof(range.diph),offset,DIPH_BYOFFSET},.lMin=-127,.lMax=127};
    DIPROPDWORD dead={.diph={sizeof(dead),sizeof(dead.diph),offset,DIPH_BYOFFSET},.dwData=0};
    HRESULT hr=IDirectInputDevice8_SetProperty(device,DIPROP_RANGE,&range.diph);
    if (FAILED(hr)){printf("DINPUT_RANGE_FAIL %08lx\n",(unsigned long)hr);return 1;}
    hr=IDirectInputDevice8_SetProperty(device,DIPROP_DEADZONE,&dead.diph);
    if (FAILED(hr)){printf("DINPUT_DEADZONE_FAIL %08lx\n",(unsigned long)hr);return 1;}
    return 0;
}
int main(int argc,char **argv)
{
    HINSTANCE inst=GetModuleHandleW(NULL);
    struct enumeration e={0};
    HWND window=NULL;
    int rc=6;
    HRESULT hr;
    if (argc!=2||!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,argv[1],-1,e.serial,128))return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    printf("bits=%u\n",(unsigned)(8*sizeof(void*)));
    hr=DirectInput8Create(inst,DIRECTINPUT_VERSION,&IID_IDirectInput8W,(void**)&e.di,NULL);
    if (FAILED(hr)){printf("DINPUT_CREATE_FAIL %08lx\n",(unsigned long)hr);goto done;}
    for (unsigned attempt=0;attempt<30;attempt++)
    {
        e.matches=e.invalid=0;
        hr=IDirectInput8_EnumDevices(e.di,DI8DEVCLASS_GAMECTRL,enum_device,&e,DIEDFL_ATTACHEDONLY);
        if (FAILED(hr)){printf("DINPUT_ENUM_FAIL %08lx\n",(unsigned long)hr);goto done;}
        if(e.matches==1&&!e.invalid&&e.matched) break;
        if(e.matched){IDirectInputDevice8_Release(e.matched);e.matched=NULL;}
        Sleep(500);
    }
    if(e.matches!=1||e.invalid||!e.matched){printf("DINPUT_IDENTITY_FAIL matches=%u invalid=%u\n",e.matches,e.invalid);goto done;}
    printf("DINPUT_IDENTITY_PASS VID=%04x PID=%04x serial=%s\n",FIXTURE_VID,FIXTURE_PID,argv[1]);
    DIDEVCAPS caps={.dwSize=sizeof(caps)};
    hr=IDirectInputDevice8_GetCapabilities(e.matched,&caps);
    if(FAILED(hr)||caps.dwAxes!=2||caps.dwButtons!=4)
    {printf("DINPUT_CAPS_FAIL hr=%08lx axes=%lu buttons=%lu\n",(unsigned long)hr,(unsigned long)caps.dwAxes,(unsigned long)caps.dwButtons);goto done;}
    puts("DINPUT_CAPS_PASS axes=2 buttons=4");
    window=CreateWindowExW(0,L"STATIC",L"CaskPort automated hidden gamepad observer",WS_OVERLAPPED,
                           0,0,1,1,NULL,NULL,inst,NULL);
    if(!window)goto done;
    if(FAILED(hr=IDirectInputDevice8_SetDataFormat(e.matched,&c_dfDIJoystick2))||
        FAILED(hr=IDirectInputDevice8_SetCooperativeLevel(e.matched,window,DISCL_BACKGROUND|DISCL_NONEXCLUSIVE))||
        axis_range(e.matched,DIJOFS_X)||axis_range(e.matched,DIJOFS_Y)||
        FAILED(hr=IDirectInputDevice8_Acquire(e.matched)))
    {printf("DINPUT_SETUP_FAIL %08lx\n",(unsigned long)hr);goto done;}
    for(unsigned step=0;step<3;step++)
    {
        char expected[32],line[32];
        printf("DINPUT_STEP_READY %u\n",step);
        snprintf(expected,sizeof(expected),"STEP %u",step);
        if(!fgets(line,sizeof(line),stdin))goto done;
        line[strcspn(line,"\r\n")]=0;
        if(strcmp(line,expected))goto done;
        DWORD deadline=GetTickCount()+10000;
        BOOL matched=FALSE;
        do
        {
            DIJOYSTATE2 state={0};
            hr=IDirectInputDevice8_Poll(e.matched);
            if(FAILED(hr)){printf("DINPUT_POLL_FAIL %08lx\n",(unsigned long)hr);goto done;}
            hr=IDirectInputDevice8_GetDeviceState(e.matched,sizeof(state),&state);
            if(FAILED(hr)){printf("DINPUT_STATE_FAIL %08lx\n",(unsigned long)hr);goto done;}
            unsigned mask=0;
            for(unsigned n=0;n<4;n++)if(state.rgbButtons[n]&0x80)mask|=1u<<n;
            if(state.lX==axes[step][0]&&state.lY==axes[step][1]&&mask==buttons[step])
            {
                printf("DINPUT_STATE_PASS %u %ld %ld %u\n",step,(long)state.lX,(long)state.lY,mask);
                matched=TRUE;break;
            }
            Sleep(20);
        }while((LONG)(GetTickCount()-deadline)<0);
        if(!matched){printf("DINPUT_STATE_TIMEOUT %u\n",step);goto done;}
    }
    puts("DINPUT_GAMEPAD_PASS");
    rc=0;
done:
    if(e.matched){IDirectInputDevice8_Unacquire(e.matched);IDirectInputDevice8_Release(e.matched);}
    if(e.di)IDirectInput8_Release(e.di);
    if(window)DestroyWindow(window);
    return rc;
}
