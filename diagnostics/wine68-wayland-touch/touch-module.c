/* Private hosted-CI fixture, never installed into a user compositor.
 * Backend calls match Weston 13.0.0 tests/weston-test.c and libweston/backend.h.
 * Deliberately no client injection protocol or configurable action stream. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>
#include <wayland-server-core.h>
#include <wayland-server-protocol.h>
#include <libweston/libweston.h>
#include <libweston/desktop.h>

/* Exported Weston 13.0.0 backend/internal declarations; not public ABI.
 * Check the installed major/version and every symbol before linking. */
void weston_seat_init(struct weston_seat *, struct weston_compositor *, const char *);
void weston_seat_release(struct weston_seat *);
int weston_seat_init_pointer(struct weston_seat *);
int weston_seat_init_keyboard(struct weston_seat *, struct xkb_keymap *);
int weston_seat_init_touch(struct weston_seat *);
struct weston_touch_device *weston_touch_create_touch_device(
    struct weston_touch *, const char *, void *, const struct weston_touch_device_ops *);
void weston_touch_device_destroy(struct weston_touch_device *);
void notify_touch_normalized(struct weston_touch_device *, const struct timespec *, int,
    const struct weston_coord_global *, const struct weston_point2d_device_normalized *, int);
void notify_touch_frame(struct weston_touch_device *);

#define TITLE "CASKPORT_TOUCH_TARGET"
struct step {int type,id,x,y;};
static const struct step sequence[]={
    {WL_TOUCH_DOWN,7,180,150},
    {WL_TOUCH_MOTION,7,320,220},
    {WL_TOUCH_MOTION,7,320,220}, /* unchanged position must reach wl_touch, but no new Wine motion */
    {WL_TOUCH_MOTION,7,460,300},
    {WL_TOUCH_UP,7,460,300},
    {WL_TOUCH_DOWN,0,210,160},
    {WL_TOUCH_DOWN,1,400,200},
    {WL_TOUCH_MOTION,0,290,220},
    {WL_TOUCH_MOTION,1,480,280},
    {WL_TOUCH_UP,0,290,220},
    {WL_TOUCH_MOTION,1,500,320},
    {WL_TOUCH_UP,1,500,320},
    {WL_TOUCH_DOWN,0,240,350}, /* reuse a real Wayland slot after up */
    {WL_TOUCH_MOTION,0,340,420},
    {WL_TOUCH_UP,0,340,420},
};
struct fixture {
    struct weston_compositor *compositor;
    struct weston_seat seat;
    struct weston_touch_device *device;
    struct wl_event_source *timer;
    struct wl_listener destroy;
    struct weston_surface *target;
    char ready[PATH_MAX];
    unsigned int index,polls;
    bool seat_valid;
};
static struct weston_coord_global position(int x,int y)
{
    return (struct weston_coord_global){.c={.x=x,.y=y}};
}
static struct weston_surface *target_main(struct weston_view *view)
{
    struct weston_surface *surface;
    struct weston_desktop_surface *desktop;
    const char *title;
    if(!view || !weston_view_is_mapped(view))return NULL;
    surface=weston_surface_get_main_surface(view->surface);
    if(!surface || !weston_surface_is_mapped(surface) || !weston_surface_is_desktop_surface(surface))return NULL;
    desktop=weston_surface_get_desktop_surface(surface);
    if(!desktop || !(title=weston_desktop_surface_get_title(desktop)) || strcmp(title,TITLE))return NULL;
    return surface;
}
static int ready_file(const char *name)
{
    struct stat st;
    char b[4]={0};
    int fd=open(name,O_RDONLY|O_NOFOLLOW|O_CLOEXEC);
    if(fd<0)return errno==ENOENT?0:-1;
    if(fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_uid!=getuid() || st.st_size!=3 ||
       read(fd,b,3)!=3 || memcmp(b,"GO\n",3)){close(fd);return -1;}
    close(fd);return 1;
}
static int fail(struct fixture *f,const char *reason)
{
    weston_log("CASK_TOUCH_FAIL %s\n",reason);
    /* No further event emission. The isolated compositor is then shut down
     * by the harness, which treats this marker as failure. */
    if(f->timer){wl_event_source_remove(f->timer);f->timer=NULL;}
    return 0;
}
static int tick(void *data)
{
    struct fixture *f=data;
    const struct step *s;
    struct weston_coord_global pos;
    struct weston_coord_surface local;
    struct weston_view *view;
    struct weston_touch *touch=f->seat.touch_state;
    struct timespec time;
    const char *verb;
    if(!f->target) {
        int ready=ready_file(f->ready);
        if(ready<0)return fail(f,"invalid-ready-marker");
        if(ready==0 || !(view=weston_compositor_pick_view(f->compositor,position(180,150))) ||
           !(f->target=target_main(view))) {
            if(++f->polls>=600)return fail(f,"no-mapped-ready-target");
            wl_event_source_timer_update(f->timer,100);return 0;
        }
        for(unsigned i=0;i<sizeof sequence/sizeof sequence[0];++i) {
            view=weston_compositor_pick_view(f->compositor,position(sequence[i].x,sequence[i].y));
            if(target_main(view)!=f->target)return fail(f,"coordinate-not-target");
        }
        weston_log("CASK_TOUCH_TARGET_MAPPED %s\n",TITLE);
    }
    if(f->index>=sizeof sequence/sizeof sequence[0]) {
        if(touch->num_tp || touch->focus)return fail(f,"touch-focus-not-cleared");
        weston_log("CASK_TOUCH_FIXTURE_DONE\n");
        wl_event_source_remove(f->timer);f->timer=NULL;return 0;
    }
    s=&sequence[f->index];
    pos=position(s->x,s->y);
    view=weston_compositor_pick_view(f->compositor,pos);
    if(target_main(view)!=f->target)return fail(f,"target-lost-before-step");
    if(s->type!=WL_TOUCH_DOWN && target_main(touch->focus)!=f->target)
        return fail(f,"wrong-touch-focus-before-step");
    local=weston_coord_global_to_surface(view,pos);
    /* Fixed fullscreen 800x600, scale=1. No coordinate adaptation:
     * if a shell/decoration changes placement classify the fixture invalid. */
    if(local.c.x < s->x-.01 || local.c.x > s->x+.01 ||
       local.c.y < s->y-.01 || local.c.y > s->y+.01)
        return fail(f,"nonidentity-surface-transform");
    weston_compositor_get_time(&time);
    verb=s->type==WL_TOUCH_DOWN?"DOWN":s->type==WL_TOUCH_MOTION?"MOTION":"UP";
    notify_touch_normalized(f->device,&time,s->id,
        s->type==WL_TOUCH_UP?NULL:&pos,NULL,s->type);
    if(s->type!=WL_TOUCH_UP && (target_main(touch->focus)!=f->target ||
       wl_list_empty(&touch->focus_resource_list)))
        return fail(f,"no-real-wl-touch-focus-resource");
    notify_touch_frame(f->device);
    weston_log("CASK_TOUCH_STEP %u %s %d %d %d focus-resources=%s contacts=%u\n",
        f->index,verb,s->id,s->x,s->y,
        wl_list_empty(&touch->focus_resource_list)?"empty":"present",touch->num_tp);
    ++f->index;
    wl_event_source_timer_update(f->timer,180);
    return 0;
}
static void destroy_fixture(struct wl_listener *l,void *data)
{
    struct fixture *f=wl_container_of(l,f,destroy);
    (void)data;
    if(f->timer)wl_event_source_remove(f->timer);
    if(f->device)weston_touch_device_destroy(f->device);
    if(f->seat_valid)weston_seat_release(&f->seat);
    wl_list_remove(&f->destroy.link);
    free(f);
}
WL_EXPORT int wet_module_init(struct weston_compositor *ec,int *argc,char *argv[])
{
    struct fixture *f;
    struct stat st;
    const char *runtime=getenv("XDG_RUNTIME_DIR");
    const char *host=getenv("RUNNER_ENVIRONMENT"),*actions=getenv("GITHUB_ACTIONS");
    const char *enabled=getenv("CASKPORT_PRIVATE_TOUCH_TEST");
    (void)argc;(void)argv;
    if(!host||strcmp(host,"github-hosted")||!actions||strcmp(actions,"true")||
       !enabled||strcmp(enabled,"1")||!runtime||lstat(runtime,&st)||!S_ISDIR(st.st_mode)||
       st.st_uid!=getuid()||(st.st_mode&077)!=0)return -1;
    f=calloc(1,sizeof(*f));if(!f)return -1;
    f->compositor=ec;
    if(snprintf(f->ready,sizeof f->ready,"%s/touch-ready",runtime)>=(int)sizeof f->ready) {free(f);return -1;}
    if(!weston_compositor_add_destroy_listener_once(ec,&f->destroy,destroy_fixture)){free(f);return -1;}
    weston_seat_init(&f->seat,ec,"caskport-test-seat");
    f->seat_valid=true;
    if(weston_seat_init_pointer(&f->seat)<0||weston_seat_init_keyboard(&f->seat,NULL)<0||
       weston_seat_init_touch(&f->seat)<0)return -1;
    f->device=weston_touch_create_touch_device(f->seat.touch_state,"caskport-test-touch",NULL,NULL);
    if(!f->device)return -1;
    f->timer=wl_event_loop_add_timer(wl_display_get_event_loop(ec->wl_display),tick,f);
    if(!f->timer)return -1;
    wl_event_source_timer_update(f->timer,100);
    weston_log("CASK_TOUCH_SEAT_READY\n");
    return 0;
}
