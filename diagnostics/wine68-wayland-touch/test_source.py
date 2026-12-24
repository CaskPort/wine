"""Compile exact existing #46 branch decisions, with red mutation controls.
Not a compositor or Wine runtime test.
"""
import re,subprocess,sys,tempfile,pathlib
root=pathlib.Path(sys.argv[1])
def extract(path,name):
    src=path.read_text()
    match=re.search(r'^(?:static )?void '+name+r'\([^;]*?\)\n\{',src,re.M)
    assert match,name
    start=match.start();end=src.index('\n}',match.end())+2
    return src[start:end]
motion=extract(root/'dlls/winewayland.drv/wayland_touch.c','touch_handle_motion')
activation=extract(root/'dlls/winewayland.drv/wayland_surface.c','wayland_surface_activate')
guard=re.search(r'    if \(old_xy == point->xy\) return;',motion)
assert guard
null_guard='if (!(token = wayland_surface_create_token(surface, TRUE))) return;'
assert null_guard in activation
headers='''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
#include <stdint.h>
#define TRUE true
struct point {long xy;};
struct xdg_activation_token_v1 {int ok;};
struct wayland_surface {void *wl_surface;void *hwnd;};
static struct {void *xdg_activation_v1;} process_wayland;
static char *process_activate_token;
static struct xdg_activation_token_v1 good;
static int calls, commits, activates, invalid, top;
static int activate_listener;
static struct xdg_activation_token_v1 *provided;
static void *InterlockedExchangePointer(void **p,void *v){void *old=*p;*p=v;return old;}
static int wayland_surface_is_toplevel(struct wayland_surface *s){(void)s;return top;}
static struct xdg_activation_token_v1 *wayland_surface_create_token(struct wayland_surface *s,int b){(void)s;assert(b);return provided;}
static void xdg_activation_token_v1_add_listener(struct xdg_activation_token_v1 *t,int *l,void *h){(void)l;(void)h;if(!t)invalid++;calls++;}
static void xdg_activation_token_v1_commit(struct xdg_activation_token_v1 *t){if(!t)invalid++;commits++;}
static void xdg_activation_v1_activate(void *a,char *t,void *s){(void)a;(void)t;(void)s;activates++;}
'''
main='''
int main(void){
    struct point p={2};struct wayland_surface s={0};
    assert(motion(1,&p)==1);assert(motion(2,&p)==0);
    process_wayland.xdg_activation_v1=&good;top=1;
    wayland_surface_activate(&s);assert(calls==0&&commits==0&&invalid==0);
    provided=&good;wayland_surface_activate(&s);assert(calls==1&&commits==1&&invalid==0);
    top=0;wayland_surface_activate(&s);assert(calls==1&&commits==1);
    top=1;process_wayland.xdg_activation_v1=NULL;wayland_surface_activate(&s);assert(calls==1&&commits==1);
    return 0;
}
'''
def check(m,a,green):
    with tempfile.TemporaryDirectory() as d:
        p=pathlib.Path(d);source=p/'probe.c';exe=p/'probe'
        # Exact selected unchanged/motion branch with marker replacing following native call.
        source.write_text(headers+'\nstatic int motion(long old_xy,struct point *point){'+m.strip().replace('return;','return 0;')+'return 1;}\n'+a+'\n'+main)
        subprocess.run(['cc','-Wall','-Wextra','-Werror','-o',str(exe),str(source)],check=True)
        run=subprocess.run([str(exe)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,cwd=p)
        assert (run.returncode==0)==green,run.returncode
check(guard.group(),activation,True)
check(guard.group().replace(' == ',' != '),activation,False)
check(guard.group(),activation.replace(null_guard,'token = wayland_surface_create_token(surface, TRUE);'),False)
print('TOUCH_SOURCE_EXTRACTED_PASS current +2 old defect mutations (not runtime)')
