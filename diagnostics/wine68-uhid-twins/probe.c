#include <windows.h>
#include <setupapi.h>
#include <hidsdi.h>
#include <hidpi.h>
#include <stdio.h>
#include <wchar.h>
#include <string.h>
#include "fixture.h"

struct snapshot {
    HANDLE a,b;
    unsigned na,nb,invalid;
};
static void close_snapshot(struct snapshot *s)
{
    if (s->a!=INVALID_HANDLE_VALUE) CloseHandle(s->a);
    if (s->b!=INVALID_HANDLE_VALUE) CloseHandle(s->b);
    s->a=s->b=INVALID_HANDLE_VALUE;
}
static int caps_ok(HANDLE h)
{
    PHIDP_PREPARSED_DATA pp=NULL;
    HIDP_CAPS caps;
    BOOL ok=HidD_GetPreparsedData(h,&pp);
    if (ok) ok=HidP_GetCaps(pp,&caps)==HIDP_STATUS_SUCCESS &&
        caps.UsagePage==FIXTURE_PAGE && caps.Usage==FIXTURE_USAGE &&
        caps.InputReportByteLength==FIXTURE_LENGTH && caps.OutputReportByteLength==FIXTURE_LENGTH;
    if (pp) HidD_FreePreparsedData(pp);
    return ok;
}
static struct snapshot enumerate(const wchar_t *a, const wchar_t *b)
{
    GUID guid;
    HDEVINFO devices;
    struct snapshot s={INVALID_HANDLE_VALUE,INVALID_HANDLE_VALUE,0,0,0};
    HidD_GetHidGuid(&guid);
    devices=SetupDiGetClassDevsW(&guid,NULL,NULL,DIGCF_PRESENT|DIGCF_DEVICEINTERFACE);
    if (devices==INVALID_HANDLE_VALUE) { s.invalid++; return s; }
    for (DWORD i=0;;++i)
    {
        SP_DEVICE_INTERFACE_DATA iface={.cbSize=sizeof(iface)};
        DWORD need=0;
        if (!SetupDiEnumDeviceInterfaces(devices,NULL,&guid,i,&iface))
        {
            if (GetLastError()!=ERROR_NO_MORE_ITEMS) s.invalid++;
            break;
        }
        SetupDiGetDeviceInterfaceDetailW(devices,&iface,NULL,0,&need,NULL);
        if (need<sizeof(SP_DEVICE_INTERFACE_DETAIL_DATA_W)||need>65536) { s.invalid++; continue; }
        SP_DEVICE_INTERFACE_DETAIL_DATA_W *detail=HeapAlloc(GetProcessHeap(),HEAP_ZERO_MEMORY,need);
        if (!detail) { s.invalid++; continue; }
        detail->cbSize=sizeof(*detail);
        if (!SetupDiGetDeviceInterfaceDetailW(devices,&iface,detail,need,NULL,NULL))
            s.invalid++;
        else
        {
            CharLowerBuffW(detail->DevicePath,(DWORD)wcslen(detail->DevicePath));
            if (wcsstr(detail->DevicePath,L"vid_f123") && wcsstr(detail->DevicePath,L"pid_c401"))
            {
                HANDLE h=CreateFileW(detail->DevicePath,GENERIC_READ|GENERIC_WRITE,
                    FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,FILE_FLAG_OVERLAPPED,NULL);
                if (h==INVALID_HANDLE_VALUE) s.invalid++;
                else
                {
                    HIDD_ATTRIBUTES attrs={.Size=sizeof(attrs)};
                    wchar_t serial[128]={0};
                    if (!HidD_GetAttributes(h,&attrs)||attrs.VendorID!=FIXTURE_VID||
                        attrs.ProductID!=FIXTURE_PID||!HidD_GetSerialNumberString(h,serial,sizeof(serial))||
                        !caps_ok(h)) s.invalid++;
                    else if (!wcscmp(serial,a))
                    {
                        s.na++;
                        if (s.a==INVALID_HANDLE_VALUE) {s.a=h; h=INVALID_HANDLE_VALUE;}
                    }
                    else if (!wcscmp(serial,b))
                    {
                        s.nb++;
                        if (s.b==INVALID_HANDLE_VALUE) {s.b=h; h=INVALID_HANDLE_VALUE;}
                    }
                    else s.invalid++;
                    if (h!=INVALID_HANDLE_VALUE) CloseHandle(h);
                }
            }
        }
        HeapFree(GetProcessHeap(),0,detail);
    }
    SetupDiDestroyDeviceInfoList(devices);
    return s;
}
static int wait_snapshot(const wchar_t *a,const wchar_t *b,unsigned expected_b,struct snapshot *s)
{
    for (unsigned attempt=0;attempt<30;++attempt)
    {
        *s=enumerate(a,b);
        if (s->na==1 && s->nb==expected_b && !s->invalid)
        {
            printf("HID_SNAPSHOT A=%u B=%u invalid=%u\n",s->na,s->nb,s->invalid);
            return 0;
        }
        close_snapshot(s);
        Sleep(500);
    }
    printf("HID_SNAPSHOT_FAIL A=%u B=%u invalid=%u\n",s->na,s->nb,s->invalid);
    return 1;
}
static int completed(HANDLE h,OVERLAPPED *ov,DWORD *got,DWORD timeout)
{
    if (WaitForSingleObject(ov->hEvent,timeout)!=WAIT_OBJECT_0)
    {
        CancelIoEx(h,ov);
        GetOverlappedResult(h,ov,got,TRUE);
        return 1;
    }
    return !GetOverlappedResult(h,ov,got,FALSE);
}
static int exchange(HANDLE h,unsigned role,unsigned step,const char *marker)
{
    unsigned char out_report[3],expected[3],actual[3]={0};
    DWORD got=0,written=0;
    OVERLAPPED in={0},out={0};
    BOOL started=FALSE;
    int rc=1;
    reports(role,step,out_report,expected);
    in.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    out.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!in.hEvent||!out.hEvent) goto done;
    if (!ReadFile(h,actual,sizeof(actual),&got,&in)&&GetLastError()!=ERROR_IO_PENDING) goto done;
    started=TRUE;
    if (!WriteFile(h,out_report,sizeof(out_report),&written,&out)&&GetLastError()!=ERROR_IO_PENDING) goto done;
    if (completed(h,&out,&written,10000)||written!=sizeof(out_report)||
        completed(h,&in,&got,10000)||got!=sizeof(actual)||memcmp(actual,expected,sizeof(actual))) goto done;
    started=FALSE;
    printf("HID_EXCHANGE_PASS %s %02x%02x%02x\n",marker,actual[0],actual[1],actual[2]);
    rc=0;
done:
    if (started){CancelIoEx(h,&in);GetOverlappedResult(h,&in,&got,TRUE);}
    if (in.hEvent) CloseHandle(in.hEvent);
    if (out.hEvent) CloseHandle(out.hEvent);
    return rc;
}
static int stale_rejected(HANDLE h)
{
    OVERLAPPED ov={0};
    unsigned char out[3],in[3];
    DWORD written=0,err;
    reports(1,0,out,in);
    ov.hEvent=CreateEventW(NULL,TRUE,FALSE,NULL);
    if (!ov.hEvent) return 1;
    BOOL ok=WriteFile(h,out,sizeof(out),&written,&ov);
    err=GetLastError();
    if (!ok && err==ERROR_IO_PENDING)
    {
        if (WaitForSingleObject(ov.hEvent,5000)!=WAIT_OBJECT_0)
        {
            CancelIoEx(h,&ov);
            GetOverlappedResult(h,&ov,&written,TRUE);
            CloseHandle(ov.hEvent);
            return 1;
        }
        ok=GetOverlappedResult(h,&ov,&written,FALSE);
        err=GetLastError();
    }
    CloseHandle(ov.hEvent);
    if (ok || !err) return 1;
    printf("STALE_B_HANDLE_REJECTED error=%lu\n",(unsigned long)err);
    return 0;
}
static int command(const char *marker,const char *expected)
{
    char line[64];
    puts(marker);
    fflush(stdout);
    if (!fgets(line,sizeof(line),stdin)) return 1;
    line[strcspn(line,"\r\n")]=0;
    return strcmp(line,expected)!=0;
}
int main(int argc,char **argv)
{
    wchar_t a[128],b[128];
    struct snapshot start={INVALID_HANDLE_VALUE,INVALID_HANDLE_VALUE,0,0,0},
                    mid=start, end=start;
    int rc=6;
    if (argc!=3 || !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,argv[1],-1,a,128) ||
        !MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,argv[2],-1,b,128) || !wcscmp(a,b)) return 2;
    setvbuf(stdout,NULL,_IONBF,0);
    printf("bits=%u\n",(unsigned)(8*sizeof(void*)));
    if (wait_snapshot(a,b,1,&start)||exchange(start.a,0,0,"A0")||
        exchange(start.b,1,0,"B0")) goto done;
    if (command("PHASE_REMOVE_B","REMOVED") || wait_snapshot(a,b,0,&mid)) goto done;
    close_snapshot(&mid);
    if (stale_rejected(start.b)||exchange(start.a,0,1,"A1")) goto done;
    CloseHandle(start.b); start.b=INVALID_HANDLE_VALUE;
    if (command("PHASE_REATTACH_B","REATTACHED") || wait_snapshot(a,b,1,&end)) goto done;
    if (exchange(start.a,0,2,"A2")||exchange(end.b,2,0,"B1")) goto done;
    puts("WINE_TWIN_HID_LIFECYCLE_PASS");
    rc=0;
done:
    close_snapshot(&start); close_snapshot(&mid); close_snapshot(&end);
    return rc;
}
