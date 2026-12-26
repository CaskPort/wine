#!/usr/bin/env python3
"""Reproduce the exact old driver ID narrowing + GetPointerType boundary."""
import pathlib, subprocess, sys, tempfile
root = pathlib.Path(sys.argv[1])
driver = (root/'dlls/winewayland.drv/wayland_touch.c').read_text()
api = (root/'dlls/win32u/input.c').read_text()
start = api.index('BOOL WINAPI NtUserGetPointerType(')
end = api.index('\n}',start)+2
body = api[start:end]
assert '    input.hi.wParamL = id;' in driver
code = r'''
#include <stdint.h>
#include <stdio.h>
typedef unsigned int UINT32;
typedef unsigned int POINTER_INPUT_TYPE;
typedef int BOOL;
#define WINAPI
#define TRACE(...) ((void)0)
#define TRUE 1
#define FALSE 0
#define PT_MOUSE 4
#define PT_TOUCH 2
#define ERROR_INVALID_PARAMETER 87
struct pointer { POINTER_INPUT_TYPE type; };
static struct pointer p = {PT_TOUCH};
static struct pointer *find_pointer(UINT32 id) { (void)id; return &p; }
static void RtlSetLastWin32Error(unsigned int e) { (void)e; }
static unsigned int driver_id(int32_t id)
{
    struct { struct { uint16_t wParamL; } hi; } input;
''' + '    input.hi.wParamL = id;' + r'''
    return input.hi.wParamL;
}
''' + body + r'''
int main(void)
{
    POINTER_INPUT_TYPE out=0;
    int fails=0;
    unsigned int id0=driver_id(0), id1=driver_id(1), id2=driver_id(65536);
    if (!NtUserGetPointerType(id0,&out) || out != PT_TOUCH) ++fails;
    if (!NtUserGetPointerType(id1,&out) || out != PT_TOUCH) ++fails;
    if (id0 == id2) ++fails;
    printf("Old C path: %d/3 identity contract failures\n", fails);
    return fails ? 1 : 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    c=pathlib.Path(d)/'red.c'
    b=pathlib.Path(d)/'red'
    c.write_text(code)
    subprocess.run(['cc','-Wall','-Wextra','-Werror',str(c),'-o',str(b)],check=True)
    sys.exit(subprocess.run([str(b)]).returncode)
