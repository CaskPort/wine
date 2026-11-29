#!/usr/bin/env python3
"""Run the real extracted layout detector against a controlled XKB stub.
Supply upstream/pre-WSI, faulty post-WSI, and corrected keyboard.c, in order.
This isolates fuzzy matching; it is not an Xorg or Windows input test.
"""
from pathlib import Path
import re, subprocess, sys, tempfile

STUB = r'''
#include <limits.h>
#include <stdio.h>
#include <string.h>
typedef struct { int unused; } Display;
typedef struct { unsigned max_keypermod; unsigned char *modifiermap; } XModifierKeymap;
typedef unsigned long KeySym;
typedef unsigned short WCHAR;
#define ShiftMask 1u
#define XK_ISO_Level3_Shift 0xfe03u
#define TRACE(...) ((void)0)
#define TRACE_(key) TRACE
#define WARN(...) ((void)0)
#define ARRAY_SIZE(a) (sizeof(a)/sizeof((a)[0]))
#define MAIN_LEN 3
static unsigned keysyms_per_keycode=2;
static int min_keycode=10, max_keycode=12;
static const char us[MAIN_LEN][4]={"2@", "pP", "^`"};
static const char jp[MAIN_LEN][4]={"2\"", "@`", "^`"};
static const struct { const char *comment; const char (*key)[MAIN_LEN][4]; } main_key_tab[]={
    {"us",&us}, {"jp",&jp}, {0,0}
};
static int XkbLookupKeySym(Display *d,int k,unsigned state,unsigned *extra,KeySym *sym)
{
    (void)d; *extra=0;
    if(k<10 || k>12) return 0;
    if(k==12) *sym=(state&ShiftMask)?0xfe50:0xfe52;
    else *sym=((state>>13)&1?jp:us)[k-10][!!(state&ShiftMask)];
    return 1;
}
static int XkbTranslateKeySym(Display *d,KeySym *sym,int flags,char *out,int len,int *extra)
{
    (void)d; (void)flags; (void)extra;
    if(!len || *sym=='p') return 0; /* exercise low-byte fallback for a printable key */
    *out=(char)*sym; return 1;
}
static char KEYBOARD_MapDeadKeysym(KeySym sym) { return sym==0xfe52?'^':'`'; }
static int ntdll_umbstowcs(const char *buf,int len,WCHAR *out,int cap)
{
    int j; for(j=0;j<len && j<cap;j++) out[j]=(unsigned char)buf[j]; return j;
}
'''
RUN = r'''
int main(void)
{
    Display d={0};
    XModifierKeymap mods={0,0};
    unsigned us=detect_keyboard_layout(&d,&mods,0), jp=detect_keyboard_layout(&d,&mods,1);
    printf("%u %u\n",us,jp);
    return 0;
}
'''
if len(sys.argv)!=4:
    raise SystemExit("usage: test-keyboard-detector.py original.c faulty.c corrected.c")
expected = ("0 1", "0 0", "0 1")
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    for label, name, want in zip(("original","faulty","corrected"),sys.argv[1:],expected):
        src=Path(name).read_text()
        m=re.search(r'^static unsigned int detect_keyboard_layout\([^\n]+\n\{.*?^\}',src,re.M|re.S)
        if m is None: raise SystemExit(f"missing detector in {name}")
        (p/"test.c").write_text(STUB+m[0]+RUN)
        subprocess.run(["cc","-std=c11","-O2","-o",str(p/"test"),str(p/"test.c")],check=True)
        got=subprocess.check_output([str(p/"test")],text=True).strip()
        if got!=want: raise SystemExit(f"{label}: got {got}, expected {want}")
        print(f"{label}: US/JP detector indexes {got}")
