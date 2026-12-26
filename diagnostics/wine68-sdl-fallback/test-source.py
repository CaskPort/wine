#!/usr/bin/env python3
"""Compile the exact fdo startup routing contract; not a Wine runtime claim."""
from pathlib import Path
import subprocess,sys,tempfile
root=Path(sys.argv[1])
src=(root/"dlls/winebus.sys/main.c").read_text()
a=src.index("static NTSTATUS fdo_pnp_dispatch(")
a=src.index("case IRP_MN_START_DEVICE:",a)
b=src.index("irp->IoStatus.Status = STATUS_SUCCESS;",a)
block=src[a:b].split(":",1)[1]
assert "if (!sdl_driver_init()) options.disable_input = TRUE;" in block
prefix=r'''
#include <assert.h>
#define TRUE 1
static struct { int disable_input; } options;
static int init_status, configured, seq;
static void bus_options_init(void) {options.disable_input=configured;seq=1;}
static void mouse_device_create(void) {assert(seq++==1);}
static void keyboard_device_create(void) {assert(seq++==2);}
static int sdl_driver_init(void) {assert(seq++==3);return init_status;}
static void udev_driver_init(void) {assert(seq++==4);assert(options.disable_input==(configured||!init_status));}
static void iohid_driver_init(void) {assert(seq++==5);}
static void route(void) {
'''
suffix=r'''
}
int main(void) {
    for(configured=0;configured<2;configured++)
        for(int failure=0;failure<2;failure++) {
            init_status=failure ? 0xc0000001 : 0;
            route();assert(seq==6);
        }
    return 0;
}
'''
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    for name,snippet,expected in [
        ("restored",block,True),
        ("old-unconditional",block.replace("if (!sdl_driver_init()) options.disable_input = TRUE;","sdl_driver_init();"),False)
    ]:
        c=p/f"{name}.c"; exe=p/name
        c.write_text(prefix+snippet+suffix)
        subprocess.run(["gcc","-Wall","-Wextra","-Werror",str(c),"-o",str(exe)],check=True)
        rc=subprocess.run([str(exe)],cwd=p,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode
        assert (rc==0)==expected,(name,rc)
print("SDL_SOURCE_CONTRACT_PASS exact restored routing, 4 positive states + old red mutation")
