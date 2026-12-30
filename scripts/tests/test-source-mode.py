#!/usr/bin/env python3
"""Exercise extracted exact C read/write/add_modes functions, with a synthetic registry."""
import argparse, pathlib, re, subprocess, tempfile
P=argparse.ArgumentParser()
P.add_argument('source',type=pathlib.Path)
P.add_argument('--baseline',action='store_true')
a=P.parse_args()
src=(a.source/'dlls/win32u/sysparams.c').read_text()
hdr=(a.source/'include/wingdi.h').read_text()
def fn(name):
    m=re.search(r'^static [^\n]+\b'+name+r'\([^\n]*\)\n\{',src,re.M)
    assert m,name
    return src[m.start():src.index('\n}',m.end())+2]
start=hdr.rindex('typedef struct',0,hdr.index('WCHAR  dmDeviceName[CCHDEVICENAME]'))
end=hdr.index('} DEVMODEW, *PDEVMODEW, *LPDEVMODEW;',start)+len('} DEVMODEW, *PDEVMODEW, *LPDEVMODEW;')
devmode=hdr[start:end]
pre=r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t DWORD,UINT; typedef uint16_t WCHAR,WORD; typedef int BOOL,HKEY;
typedef struct {int32_t x,y;} POINTL;
#define CCHDEVICENAME 32
#define CCHFORMNAME 32
#define DUMMYSTRUCTNAME1
#define DUMMYSTRUCTNAME2
#define DUMMYUNIONNAME1
#define DUMMYUNIONNAME2
#define TRUE 1
#define FALSE 0
#define MAX_PATH 260
#define REG_BINARY 3
#define REG_DWORD 4
#define ENUM_CURRENT_SETTINGS ((UINT)-1)
#define ENUM_REGISTRY_SETTINGS ((UINT)-2)
#define WINE_ENUM_PHYSICAL_SETTINGS ((UINT)-3)
#define DM_POSITION 0x20
#define DM_PELSWIDTH 0x80000
#define DM_PELSHEIGHT 0x100000
#define DM_BITSPERPEL 0x40000
#define DISPLAY_DEVICE_ATTACHED_TO_DESKTOP 1
#define TRACE(...) ((void)0)
#define WARN(...) ((void)0)
'''
stub=r'''
_Static_assert(sizeof(DEVMODEW)==220,"wire DEVMODEW");
_Static_assert(offsetof(DEVMODEW,dmFields)==72,"wire start");
_Static_assert(offsetof(DEVMODEW,dmICMMethod)==188,"wire tail");
enum {FULL=148,USED=116};
typedef struct {DWORD TitleIndex,Type,DataLength; unsigned char Data[1];} KEY_VALUE_PARTIAL_INFORMATION;
static unsigned char stored[3][FULL],written[3][FULL];
static int exists[3],writes[3],emulate_modeset,emulate_modelist,steam,virtual_result;
static WCHAR physicalW[]={ 'P',0 },modesW[]={ 'M',0 },mode_countW[]={ 'N',0 };
struct source { HKEY key; unsigned state_flags,mode_count; DEVMODEW current,physical; int entry; };
static struct source source_object;
static int sources;
struct device_manager_ctx {BOOL is_primary; DEVMODEW primary;};
#define LIST_ENTRY(p,typ,field) (&source_object)
#define list_empty(p) ((void)(p),0)
#define list_tail(p) ((void)(p),0)
static BOOL has_wm(const char *s){assert(!strcmp(s,"steamcompmgr"));return steam;}
static const struct {BOOL (*pHasWindowManager)(const char *);} driver={has_wm},*user_driver=&driver;
static void asciiz_to_unicode(WCHAR *out,const char *s){while((*out++=(unsigned char)*s++));}
static int idx(int c){return c=='C'?0:c=='R'?1:c=='P'?2:-1;}
static BOOL set_reg_value(HKEY key,const WCHAR *name,DWORD type,const void *p,size_t n)
{
    int i=idx(name[0]);(void)key;
    if(i>=0){assert(type==REG_BINARY && n==FULL);memcpy(written[i],p,FULL);writes[i]++;}
    return TRUE;
}
static BOOL query_reg_ascii_value(HKEY key,const char *name,KEY_VALUE_PARTIAL_INFORMATION *v,size_t n)
{
    int i=idx(name[0]);(void)key;assert(i>=0 && n>=offsetof(KEY_VALUE_PARTIAL_INFORMATION,Data)+FULL);
    if(!exists[i]) return FALSE;
    v->Type=REG_BINARY;v->DataLength=FULL;memcpy(v->Data,stored[i],FULL);return TRUE;
}
static void reg_delete_value(HKEY key,const WCHAR *name){(void)key;assert(name==physicalW);}
static DEVMODEW *get_virtual_modes(const DEVMODEW *c,const DEVMODEW *p,const DEVMODEW *h,UINT hn,UINT *n)
{
    (void)p;(void)h;(void)hn;
    if(!virtual_result) return NULL;
    DEVMODEW *m=malloc(sizeof(*m));assert(m);*m=*c;*n=1;return m;
}
'''
test=r'''
static void reset(void){memset(exists,0,sizeof(exists));memset(writes,0,sizeof(writes));
    memset(stored,0,sizeof(stored));memset(written,0,sizeof(written));
    memset(&source_object,0,sizeof(source_object));source_object.state_flags=1;
    emulate_modeset=emulate_modelist=steam=virtual_result=0;}
static DEVMODEW mode(int x,int tail)
{
    DEVMODEW m={.dmSize=sizeof(DEVMODEW),.dmFields=DM_POSITION|DM_PELSWIDTH|DM_PELSHEIGHT|DM_BITSPERPEL,
        .dmPosition={x,7},.dmPelsWidth=1280,.dmPelsHeight=720,.dmBitsPerPel=32,.dmDisplayFrequency=60};
    memset(&m.dmICMMethod,tail,FULL-USED);return m;
}
static int equal_tail(int i,int value){for(int j=USED;j<FULL;j++)if(written[i][j]!=value)return 0;return 1;}
static int check(int condition,const char *label){printf("%s %s\n",condition?"PASS":"FAIL",label);return !condition;}
int main(void)
{
    int failures=0;struct device_manager_ctx ctx={0};DEVMODEW current=mode(100,0x77),previous=mode(1,0x93);
    /* Single-output path: successful prior Current read, virtual list path writes the local. */
    reset();exists[0]=1;memcpy(stored[0],&previous.dmFields,FULL);virtual_result=1;
    add_modes(&current,1,&current,&ctx);
    failures+=check(writes[0]==1 && equal_tail(0,0),"read-then-write Current tail is initialized");
    DEVMODEW expected=previous;expected.dmPosition=current.dmPosition;
    failures+=check(!memcmp(written[0],&expected.dmFields,USED),"Current keeps all persisted display fields except intended position refresh");
    failures+=check(writes[2]==1 && equal_tail(2,0x77),"fully populated Physical mode preserved");
    /* Existing registry mode position refresh reads partial Registry into local. */
    reset();exists[1]=1;memcpy(stored[1],&previous.dmFields,FULL);
    DEVMODEW modes[2]={current,current};add_modes(&current,2,modes,&ctx);
    failures+=check(writes[1]==1 && equal_tail(1,0),"read-then-write Registry tail is initialized");
    failures+=check(!memcmp(written[1],&expected.dmFields,USED),"Registry keeps legitimate display fields");
    failures+=check(writes[0]==1 && equal_tail(0,0x77),"ordinary complete Current mode is not truncated or rewritten");
    /* Gamescope route also reads into virtual before persisting. */
    reset();emulate_modelist=steam=1;exists[0]=1;memcpy(stored[0],&previous.dmFields,FULL);
    add_modes(&current,2,modes,&ctx);
    failures+=check(writes[0]==1 && equal_tail(0,0),"Gamescope successful partial read has initialized tail");
    failures+=check(!memcmp(written[0],&expected.dmFields,USED),"Gamescope display fields preserved");
    /* Failed read falls back to complete physical source image. */
    reset();virtual_result=1;add_modes(&current,1,&current,&ctx);
    failures+=check(writes[0]==1 && equal_tail(0,0x77),"missing Current uses legitimate complete fallback");
    /* Direct writer must preserve all 148 bytes including explicitly provided tail. */
    reset();for(UINT i=0;i<3;i++) write_source_mode(0,(UINT)-1-i,&current);
    failures+=check(writes[0]==1 && writes[1]==1 && writes[2]==1 && equal_tail(0,0x77)&&equal_tail(1,0x77)&&equal_tail(2,0x77),"direct 148-byte serialization unchanged for every key");
    return failures?1:0;
}
'''
whole=pre+devmode+stub+'\n'+'\n'.join(fn(n) for n in ['is_detached_mode','write_source_mode','read_source_mode','sync_mode_position','add_modes'])+test
with tempfile.TemporaryDirectory() as d:
    c=pathlib.Path(d)/'test.c'; exe=c.with_suffix('')
    c.write_text(whole)
    subprocess.run(['gcc','-std=gnu11','-O0','-Wall','-Wextra','-Werror','-ftrivial-auto-var-init=pattern',str(c),'-o',str(exe)],check=True)
    r=subprocess.run([str(exe)],capture_output=True,text=True)
    print(r.stdout,end='')
    assert not r.stderr,r.stderr
    lines=r.stdout.splitlines()
    assert len(lines)==10,'missing test result'
    expected={
        'FAIL read-then-write Current tail is initialized',
        'FAIL read-then-write Registry tail is initialized',
        'FAIL Gamescope successful partial read has initialized tail',
    }
    if a.baseline:
        assert r.returncode==1 and {x for x in lines if x.startswith('FAIL ')}==expected,'baseline must fail only intended assertions'
    else:
        assert r.returncode==0 and all(x.startswith('PASS ') for x in lines),'candidate must pass all assertions'
