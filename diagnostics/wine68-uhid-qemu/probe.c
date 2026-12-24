#include <windows.h>
#include <setupapi.h>
#include <hidsdi.h>
#include <hidpi.h>
#include <stdio.h>
#include <wchar.h>
#include <string.h>
#include "fixture.h"

static HANDLE find_fixture(const wchar_t *serial, unsigned *matches)
{
    GUID guid;
    HDEVINFO devices;
    HANDLE chosen=INVALID_HANDLE_VALUE;
    HidD_GetHidGuid(&guid);
    devices=SetupDiGetClassDevsW(&guid,NULL,NULL,DIGCF_PRESENT|DIGCF_DEVICEINTERFACE);
    *matches=0;
    if (devices==INVALID_HANDLE_VALUE) return chosen;
    for (DWORD i=0;;++i)
    {
        SP_DEVICE_INTERFACE_DATA iface={.cbSize=sizeof(iface)};
        DWORD need=0;
        if (!SetupDiEnumDeviceInterfaces(devices,NULL,&guid,i,&iface)) break;
        SetupDiGetDeviceInterfaceDetailW(devices,&iface,NULL,0,&need,NULL);
        if (need<sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_W) || need>65536) continue;
        SP_DEVICE_INTERFACE_DETAIL_DATA_W *detail=HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,need);
        if (!detail) continue;
        detail->cbSize=sizeof(*detail);
        if (SetupDiGetDeviceInterfaceDetailW(devices,&iface,detail,need,NULL,NULL))
        {
            /* Do not open unrelated devices. Exact attributes/serial verified too. */
            CharLowerBuffW(detail->DevicePath,(DWORD)wcslen(detail->DevicePath));
            if (wcsstr(detail->DevicePath,L"vid_f123") && wcsstr(detail->DevicePath,L"pid_c401"))
            {
                HANDLE h=CreateFileW(detail->DevicePath,GENERIC_READ|GENERIC_WRITE,
                    FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,FILE_FLAG_OVERLAPPED,NULL);
                if (h!=INVALID_HANDLE_VALUE)
                {
                    HIDD_ATTRIBUTES a={.Size=sizeof(a)};
                    wchar_t actual[128]={0};
                    if (HidD_GetAttributes(h,&a) && a.VendorID==FIXTURE_VID &&
                        a.ProductID==FIXTURE_PID &&
                        HidD_GetSerialNumberString(h,actual,sizeof(actual)) &&
                        !wcscmp(actual,serial))
                    {
                        ++*matches;
                        if (chosen==INVALID_HANDLE_VALUE) { chosen=h; h=INVALID_HANDLE_VALUE; }
                    }
                    if (h!=INVALID_HANDLE_VALUE) CloseHandle(h);
                }
            }
        }
        HeapFree(GetProcessHeap(),0,detail);
    }
    SetupDiDestroyDeviceInfoList(devices);
    return chosen;
}
static int completed(HANDLE h, OVERLAPPED *ov, DWORD *got, DWORD timeout)
{
    if (WaitForSingleObject(ov->hEvent,timeout)!=WAIT_OBJECT_0)
    {
        CancelIoEx(h,ov);
        GetOverlappedResult(h,ov,got,TRUE);
        return 1;
    }
    return !GetOverlappedResult(h,ov,got,FALSE);
}
int main(int argc,char **argv)
{
    wchar_t serial[128];
    HANDLE h=INVALID_HANDLE_VALUE;
    PHIDP_PREPARSED_DATA pp=NULL;
    HIDP_CAPS caps;
    unsigned matches;
    unsigned char readback[FIXTURE_LENGTH]={0};
    DWORD got=0, written=0;
    int rc=6;
    OVERLAPPED in={0}, out={0};
    BOOL started=FALSE;
    if (argc!=2 || !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,argv[1],-1,serial,128))
        return 2;
    printf("bits=%u\n",(unsigned)(sizeof(void*)*8));
    for (unsigned attempt=0;attempt<30;++attempt)
    {
        h=find_fixture(serial,&matches);
        if (h!=INVALID_HANDLE_VALUE) break;
        Sleep(500);
    }
    if (h==INVALID_HANDLE_VALUE || matches!=1) { rc=3; goto done; }
    printf("HID_IDENTITY_MATCH serial=%s\n",argv[1]);
    if (!HidD_GetPreparsedData(h,&pp) || HidP_GetCaps(pp,&caps)!=HIDP_STATUS_SUCCESS ||
        caps.UsagePage!=FIXTURE_PAGE || caps.Usage!=FIXTURE_USAGE ||
        caps.InputReportByteLength!=FIXTURE_LENGTH || caps.OutputReportByteLength!=FIXTURE_LENGTH)
        goto done;
    printf("HID_CAPS_PASS usage=%04x:%04x in=%u out=%u\n",caps.UsagePage,caps.Usage,
           caps.InputReportByteLength,caps.OutputReportByteLength);
    in.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    out.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!in.hEvent || !out.hEvent) goto done;
    if (!ReadFile(h,readback,sizeof(readback),&got,&in) && GetLastError()!=ERROR_IO_PENDING)
        goto done;
    started=TRUE;
    if (!WriteFile(h,output_report,sizeof(output_report),&written,&out) &&
        GetLastError()!=ERROR_IO_PENDING) goto done;
    if (completed(h,&out,&written,10000) || written!=sizeof(output_report) ||
        completed(h,&in,&got,10000) || got!=sizeof(readback)) goto done;
    started=FALSE;
    printf("HID_INPUT_OBSERVED %02x%02x%02x\n",readback[0],readback[1],readback[2]);
    rc=memcmp(readback,input_report,sizeof(readback))?7:0;
    if (!rc) puts("WINE_HID_ROUNDTRIP_PASS");
done:
    if (started)
    {
        CancelIoEx(h,&in);
        GetOverlappedResult(h,&in,&got,TRUE);
    }
    if (in.hEvent) CloseHandle(in.hEvent);
    if (out.hEvent) CloseHandle(out.hEvent);
    if (pp) HidD_FreePreparsedData(pp);
    if (h!=INVALID_HANDLE_VALUE) CloseHandle(h);
    return rc;
}
