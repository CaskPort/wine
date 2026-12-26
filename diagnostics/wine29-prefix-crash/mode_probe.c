/* Disposable real Wine display-mode/registry witness. No OS permission or user input. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <wchar.h>

#ifndef EXPECTED_BITS
#error EXPECTED_BITS required
#endif
enum { RAW_SIZE=148, USED_SIZE=116, POS_OFF=4, FORM_OFF=30, REFRESH_OPCODE=6 };
_Static_assert(sizeof(DEVMODEW)==220,"DEVMODEW size");
_Static_assert(offsetof(DEVMODEW,dmFields)==72,"dmFields offset");
_Static_assert(offsetof(DEVMODEW,dmICMMethod)-offsetof(DEVMODEW,dmFields)==USED_SIZE,"reader size");
_Static_assert(offsetof(DEVMODEW,dmFormName)-offsetof(DEVMODEW,dmFields)==FORM_OFF,"form marker offset");
_Static_assert(offsetof(DEVMODEW,dmPosition)-offsetof(DEVMODEW,dmFields)==POS_OFF,"position offset");
_Static_assert(sizeof(void*)*8==EXPECTED_BITS,"probe architecture");
typedef ULONG_PTR (WINAPI *refresh_fn)(ULONG);

static void check(int condition,const char *why)
{
    if (!condition) { fprintf(stderr,"PROBE_FAIL %s last_error=%lu\n",why,(unsigned long)GetLastError()); ExitProcess(2); }
}
static void tag(const char *phase,int round)
{
    printf("MODE_TAG %s %d %d\n",phase,EXPECTED_BITS,round);fflush(stdout);
}
static void record(const char *phase,int round,const char *name,const BYTE *data)
{
    printf("MODE_RECORD %s %d %d %s ",phase,EXPECTED_BITS,round,name);
    for (size_t i=0;i<RAW_SIZE;i++) printf("%02x",(unsigned)data[i]);
    putchar('\n');fflush(stdout);
}
static HKEY open_source(void)
{
    HKEY video=NULL,key=NULL;DWORD type=0,size;
    WCHAR value[512],path[768];
    static const WCHAR native[]=L"\\Registry\\Machine\\";
    static const WCHAR root[]=L"System\\CurrentControlSet\\Hardware Profiles\\Current\\";
    static const WCHAR expected[]=L"System\\CurrentControlSet\\Control\\Video\\";
    check(RegOpenKeyExW(HKEY_LOCAL_MACHINE,L"HARDWARE\\DEVICEMAP\\VIDEO",0,KEY_READ|KEY_WOW64_64KEY,&video)==ERROR_SUCCESS,"video map");
    size=sizeof(value);
    check(RegQueryValueExW(video,L"\\Device\\Video0",NULL,&type,(BYTE*)value,&size)==ERROR_SUCCESS &&
          type==REG_SZ && size>=sizeof(WCHAR) && size<=sizeof(value) && size%sizeof(WCHAR)==0 &&
          value[size/sizeof(WCHAR)-1]==0 && wcslen(value)+1==size/sizeof(WCHAR),"Video0 identity");
    check(RegQueryValueExW(video,L"\\Device\\Video1",NULL,NULL,NULL,NULL)==ERROR_FILE_NOT_FOUND,"multiple display sources");
    RegCloseKey(video);
    check(wcsncmp(value,native,ARRAYSIZE(native)-1)==0 &&
          wcsncmp(value+ARRAYSIZE(native)-1,expected,ARRAYSIZE(expected)-1)==0,"unexpected video key");
    check(wcslen(root)+wcslen(value+ARRAYSIZE(native)-1)+1<ARRAYSIZE(path),"key length");
    wcscpy(path,root);wcscat(path,value+ARRAYSIZE(native)-1);
    check(RegOpenKeyExW(HKEY_LOCAL_MACHINE,path,0,KEY_QUERY_VALUE|KEY_SET_VALUE|KEY_WOW64_64KEY,&key)==ERROR_SUCCESS,"source alias key");
    return key;
}
static void read_mode(HKEY key,const WCHAR *name,BYTE *raw)
{
    DWORD type=0,size=RAW_SIZE;
    check(RegQueryValueExW(key,name,NULL,&type,raw,&size)==ERROR_SUCCESS && type==REG_BINARY && size==RAW_SIZE,"raw source mode size/type");
}
static void seed_mode(HKEY key,const WCHAR *name,BYTE *raw,int round,int which)
{
    DWORD fields;
    memcpy(&fields,raw,sizeof(fields));
    /* Form name is a copied but inactive display field; no fake active
     * size/refresh/bit depth is substituted here. The unique marker proves
     * the real successful registry-read path, not the driver-cold fallback. */
    check((fields&DM_FORMNAME)==0 && (fields&DM_POSITION)!=0,"marker field or position unsupported");
    raw[FORM_OFF]=0xc1;raw[FORM_OFF+1]=(BYTE)EXPECTED_BITS;
    raw[FORM_OFF+2]=(BYTE)round;raw[FORM_OFF+3]=(BYTE)which;
    memset(raw+USED_SIZE,(BYTE)(0xa0+round+which),RAW_SIZE-USED_SIZE);
    if (which==2)
    {
        LONG position[2]={17+round,23+round};
        memcpy(raw+POS_OFF,position,sizeof(position));
    }
    check(RegSetValueExW(key,name,0,REG_BINARY,raw,RAW_SIZE)==ERROR_SUCCESS,"seed test-only valid mode record");
    BYTE readback[RAW_SIZE];
    read_mode(key,name,readback);
    check(!memcmp(raw,readback,RAW_SIZE),"seed readback");
}
static DEVMODEW display(const WCHAR *device)
{
    DEVMODEW m;memset(&m,0,sizeof(m));m.dmSize=sizeof(m);
    check(EnumDisplaySettingsW(device,ENUM_CURRENT_SETTINGS,&m),"EnumDisplaySettings current");
    return m;
}
static void display_record(const char *phase,const DEVMODEW *m)
{
    printf("MODE_DISPLAY %s %d %lu %lu %lu %lu %ld %ld\n",phase,EXPECTED_BITS,
           (unsigned long)m->dmPelsWidth,(unsigned long)m->dmPelsHeight,(unsigned long)m->dmBitsPerPel,
           (unsigned long)m->dmDisplayFrequency,(long)m->dmPosition.x,(long)m->dmPosition.y);fflush(stdout);
}
static void transition(const WCHAR *device,DEVMODEW *m)
{
    m->dmFields=DM_PELSWIDTH|DM_PELSHEIGHT|DM_BITSPERPEL|DM_DISPLAYFREQUENCY|DM_POSITION;
    check(ChangeDisplaySettingsExW(device,m,NULL,0,NULL)==DISP_CHANGE_SUCCESSFUL,"public mode change");
}
int main(void)
{
    DISPLAY_DEVICEW device={0},extra={0};
    DEVMODEW original,wanted={0},restore={0},enumerated,after;
    HKEY key;
    BYTE current[RAW_SIZE],registry[RAW_SIZE],returned[RAW_SIZE];
    FARPROC symbol;
    refresh_fn refresh;
    int found=0,found_restore=0;
    printf("MODE_PID %d %lx\n",EXPECTED_BITS,(unsigned long)GetCurrentProcessId());fflush(stdout);
    device.cb=sizeof(device);extra.cb=sizeof(extra);
    check(EnumDisplayDevicesW(NULL,0,&device,0),"first display");
    check((device.StateFlags&(DISPLAY_DEVICE_ATTACHED_TO_DESKTOP|DISPLAY_DEVICE_PRIMARY_DEVICE))==
          (DISPLAY_DEVICE_ATTACHED_TO_DESKTOP|DISPLAY_DEVICE_PRIMARY_DEVICE),"first display not primary attached");
    check(!EnumDisplayDevicesW(NULL,1,&extra,0),"more than one Windows display");
    original=display(device.DeviceName);
    display_record("original",&original);
    check(original.dmPelsWidth==1280 && original.dmPelsHeight==800 && original.dmBitsPerPel==32 &&
          original.dmPosition.x==0 && original.dmPosition.y==0,"unexpected initial synthetic topology");
    /* Xvfb current refresh can be zero (unspecified); the real Wine
     * advertised list includes explicit 60 Hz modes for both resolutions. */
    check(original.dmDisplayFrequency==0 || original.dmDisplayFrequency==60,"unexpected fixture refresh");
    for (DWORD i=0;i<512;i++)
    {
        memset(&enumerated,0,sizeof(enumerated));enumerated.dmSize=sizeof(enumerated);
        if (!EnumDisplaySettingsW(device.DeviceName,i,&enumerated)) break;
        if (enumerated.dmBitsPerPel!=32 || enumerated.dmDisplayFrequency!=60 ||
            (enumerated.dmFields&(DM_PELSWIDTH|DM_PELSHEIGHT|DM_BITSPERPEL|DM_DISPLAYFREQUENCY))!=
            (DM_PELSWIDTH|DM_PELSHEIGHT|DM_BITSPERPEL|DM_DISPLAYFREQUENCY)) continue;
        if (!found && enumerated.dmPelsWidth==800 && enumerated.dmPelsHeight==600)
        {wanted=enumerated;found=1;}
        if (!found_restore && enumerated.dmPelsWidth==1280 && enumerated.dmPelsHeight==800)
        {restore=enumerated;found_restore=1;}
        if (found && found_restore) break;
    }
    check(found && found_restore,"legitimate advertised fixture modes absent");
    wanted.dmPosition=original.dmPosition;
    restore.dmPosition=original.dmPosition;
    display_record("advertised_change",&wanted);
    display_record("advertised_restore",&restore);
    transition(device.DeviceName,&wanted);
    after=display(device.DeviceName);
    display_record("changed",&after);
    check(after.dmPelsWidth==800 && after.dmPelsHeight==600 && after.dmBitsPerPel==32 &&
          after.dmDisplayFrequency==wanted.dmDisplayFrequency && after.dmPosition.x==0 && after.dmPosition.y==0,"public transition not observed");
    symbol=GetProcAddress(GetModuleHandleW(L"win32u.dll"),"NtUserCallNoParam");
    check(symbol!=NULL && sizeof(symbol)==sizeof(refresh),"Wine private refresh opcode unavailable");
    memcpy(&refresh,&symbol,sizeof(refresh));
    for (int round=1;round<=2;round++)
    {
        key=open_source();
        read_mode(key,L"Current",current);read_mode(key,L"Registry",registry);
        record("before",round,"Current",current);record("before",round,"Registry",registry);
        seed_mode(key,L"Current",current,round,1);
        seed_mode(key,L"Registry",registry,round,2);
        record("seed",round,"Current",current);record("seed",round,"Registry",registry);
        RegCloseKey(key);
        tag("REFRESH_BEGIN",round);
        /* Exact source-pinned test entry point, same actual backend refresh
         * used by the XRandR handler. No fake host event or production change. */
        check(refresh(REFRESH_OPCODE)==1,"refresh opcode return");
        tag("REFRESH_END",round);
        key=open_source();
        read_mode(key,L"Current",returned);record("after",round,"Current",returned);
        read_mode(key,L"Registry",returned);record("after",round,"Registry",returned);
        RegCloseKey(key);
        after=display(device.DeviceName);display_record(round==1?"refresh1":"refresh2",&after);
        check(after.dmPelsWidth==800 && after.dmPelsHeight==600 && after.dmBitsPerPel==original.dmBitsPerPel &&
              after.dmDisplayFrequency==wanted.dmDisplayFrequency && after.dmPosition.x==0 && after.dmPosition.y==0,"display fields lost after actual refresh");
    }
    transition(device.DeviceName,&restore);
    after=display(device.DeviceName);display_record("restored",&after);
    check(after.dmPelsWidth==1280 && after.dmPelsHeight==800 && after.dmBitsPerPel==original.dmBitsPerPel &&
          (after.dmDisplayFrequency==restore.dmDisplayFrequency ||
           (original.dmDisplayFrequency==0 && after.dmDisplayFrequency==0)) &&
          after.dmPosition.x==0 && after.dmPosition.y==0,"public restore not observed");
    key=open_source();read_mode(key,L"Current",returned);record("restored",0,"Current",returned);RegCloseKey(key);
    tag("DONE",0);
    return 0;
}
