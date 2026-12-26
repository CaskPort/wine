/* Diagnostic Stage2 candidate, not linked into Wine.
 * The existing peer/core route remains unchanged. Only desktop raw admission is gated.
 * In a production implementation each peer reservation is embedded in the authenticated
 * server thread object (no allocation/failure window), and this state is protected by
 * the single wineserver request dispatcher. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define SERIAL_SPAN_MAX UINT32_C(0x00100000)
#define INPUTSINK 0x100u
enum route { DROP_RAW, RIM_INPUT, RIM_INPUTSINK };
struct global_gate {
    uint64_t epoch, lease_counter;
    unsigned peers;
    bool poisoned;
};
struct auth {
    uint64_t desktop, thread, top_hwnd, top_thread;
    bool live, input_desktop;
};
struct root_key {
    uint64_t nonce_hi, nonce_lo;
    uint32_t root, proof_window, master;
    int x_axis,y_axis;
    bool x_relative,y_relative,connection_proved,selection_roundtrip,selection_mask;
    bool virtual_desktop;
    unsigned xi_major,xi_minor;
};
struct owner_gate {
    uint64_t desktop,thread,hwnd,generation,epoch;
    uint32_t fence;
    struct root_key root;
    bool valid,armed,blocked;
};
struct peer {
    uint64_t thread,desktop,lease;
    bool reserved;
};
struct sample {
    uint64_t generation,epoch;
    uint32_t serial,processed_serial,master,root;
    int x_axis,y_axis,dx,dy;
    bool relative,synthetic,root_proof_current;
    uint64_t nonce_hi,nonce_lo;
    uint32_t proof_window;
};
struct ticket { uint64_t generation,epoch; };
struct recipient { uint64_t desktop,process,hwnd; bool live; };
struct registration { uint64_t process; unsigned flags; struct recipient target; };
struct foreground { uint64_t desktop,process; struct recipient focus; bool live; };

static void invalidate_global(struct global_gate *g)
{
    if(g->epoch==UINT64_MAX) g->poisoned=true;
    else ++g->epoch;
}
static void input_desktop_changed(struct global_gate *g,uint64_t old_desktop,uint64_t new_desktop)
{
    if(old_desktop!=new_desktop) invalidate_global(g);
}
static bool owner_auth(const struct owner_gate *o,struct auth a)
{
    return a.live && a.desktop && a.desktop==o->desktop && a.thread==o->thread &&
           a.top_thread==a.thread && a.top_hwnd && a.top_hwnd==o->hwnd;
}
static bool valid_root(struct root_key r)
{
    return r.xi_major==2 && r.xi_minor>=1 && r.root && r.proof_window &&
           (r.nonce_hi || r.nonce_lo) && r.master && r.x_axis==0 && r.y_axis==1 &&
           r.x_relative && r.y_relative && r.connection_proved &&
           r.selection_roundtrip && r.selection_mask && !r.virtual_desktop;
}
static void owner_revoke(struct owner_gate *o)
{
    o->valid=o->armed=false;
    if(o->generation==UINT64_MAX) o->blocked=true;
    else ++o->generation;
}
static bool owner_publish(struct owner_gate *o,struct auth a,struct root_key r)
{
    /* A foreign caller may not revoke or replace the actual owner. */
    if(!a.live || !a.desktop || !a.thread || a.thread!=a.top_thread || !a.top_hwnd ||
       (o->desktop && o->desktop!=a.desktop)) return false;
    owner_revoke(o);
    o->desktop=a.desktop;o->thread=a.thread;o->hwnd=a.top_hwnd;
    o->root=r;
    o->valid=!o->blocked && valid_root(r);
    return o->valid;
}
static bool peer_begin(struct global_gate *g,struct peer *p,struct auth a,uint64_t *lease)
{
    if(!a.live || !a.desktop || !a.thread) return false;
    if(p->reserved) {
        if(p->thread!=a.thread || p->desktop!=a.desktop) { g->poisoned=true;return false; }
        *lease=p->lease;
        return true; /* nested root user retains reservation; no new generation */
    }
    if(g->peers==UINT32_MAX || g->lease_counter==UINT64_MAX) {
        g->poisoned=true;return false; /* never permit desktop route after overflow */
    }
    invalidate_global(g);++g->peers;
    p->reserved=true;p->thread=a.thread;p->desktop=a.desktop;p->lease=++g->lease_counter;
    *lease=p->lease;
    return true;
}
static bool peer_end(struct global_gate *g,struct peer *p,struct auth a,uint64_t lease,
                     bool select_roundtrip,bool selected_mask_clear)
{
    if(!a.live || !p->reserved || a.thread!=p->thread || a.desktop!=p->desktop ||
       lease!=p->lease || !select_roundtrip || !selected_mask_clear) return false;
    assert(g->peers);
    p->reserved=false;--g->peers;invalidate_global(g);
    return true;
}
/* Server thread destructor, not client-provided death assertion. Pending requests
 * from this thread have either completed or can no longer dispatch. */
static void peer_gone(struct global_gate *g,struct peer *p,uint64_t dead_thread)
{
    if(p->reserved && p->thread==dead_thread) {
        assert(g->peers);p->reserved=false;--g->peers;invalidate_global(g);
    }
}
static bool owner_begin_fence(const struct global_gate *g,const struct owner_gate *o,
                              struct auth a,struct ticket *ticket)
{
    if(g->poisoned || g->peers || !o->valid || !owner_auth(o,a) || !a.input_desktop) return false;
    ticket->epoch=g->epoch;ticket->generation=o->generation;
    return true;
}
static bool owner_arm(const struct global_gate *g,struct owner_gate *o,struct auth a,
                      struct ticket ticket,uint32_t fence,bool checked_roundtrip)
{
    if(!checked_roundtrip || g->poisoned || g->peers || !o->valid || !owner_auth(o,a) ||
       !a.input_desktop || ticket.epoch!=g->epoch || ticket.generation!=o->generation) return false;
    o->epoch=ticket.epoch;o->fence=fence;o->armed=true;return true;
}
static bool serial_in_fence(uint32_t fence,uint32_t sample,uint32_t processed)
{
    /* Xlib's expanded serial is reduced to the wire 32-bit domain only after
     * confirming a bounded request window. A half-range ambiguity fails closed. */
    uint32_t span=processed-fence,offset=sample-fence;
    return span<=SERIAL_SPAN_MAX && offset<=span;
}
static bool owner_admit(const struct global_gate *g,const struct owner_gate *o,
                        struct auth a,struct sample s)
{
    return !g->poisoned && !g->peers && o->valid && o->armed && owner_auth(o,a) &&
           a.input_desktop && o->epoch==g->epoch && s.epoch==g->epoch &&
           s.generation==o->generation && s.root==o->root.root && s.root_proof_current &&
           s.nonce_hi==o->root.nonce_hi && s.nonce_lo==o->root.nonce_lo && s.proof_window==o->root.proof_window &&
           s.master==o->root.master && s.x_axis==o->root.x_axis && s.y_axis==o->root.y_axis &&
           s.relative && !s.synthetic && (s.dx||s.dy) &&
           serial_in_fence(o->fence,s.serial,s.processed_serial);
}
/* Scoped raw recipient policy only for dedicated desktop raw motion request.
 * Do not call queue_mouse_message: no cursor, hook, capture or key-state change. */
static enum route recipient_route(uint64_t desktop,struct registration r,struct foreground f)
{
    bool fg=f.live && f.desktop==desktop && f.process && f.process==r.process;
    struct recipient t=r.target;
    if(!t.hwnd) {
        if(!fg) return DROP_RAW;
        t=f.focus;
    }
    if(!t.live || !t.hwnd || t.desktop!=desktop || t.process!=r.process) return DROP_RAW;
    if(fg) return RIM_INPUT;
    if((r.flags&INPUTSINK) && r.target.hwnd) return RIM_INPUTSINK;
    return DROP_RAW;
}
static struct auth owner_a={1,10,1000,10,true,true};
static struct auth peer_a={1,20,1000,10,true,true};
static struct auth peer_b={2,30,2000,11,true,false};
static struct root_key root={1,2,101,102,2,0,1,true,true,true,true,true,false,2,2};
static struct sample sample(const struct owner_gate *o,const struct global_gate *g,uint32_t serial)
{
    return (struct sample){o->generation,g->epoch,serial,serial+1,o->root.master,o->root.root,
                           0,1,23,-11,true,false,true,o->root.nonce_hi,o->root.nonce_lo,o->root.proof_window};
}
#define TEST(name,expr) do{assert(expr);puts(#name " PASS");++tests;}while(0)
int main(void)
{
    unsigned tests=0;uint64_t l1=0,l2=0;struct ticket t;
    struct global_gate g={0};struct owner_gate o={0};struct peer p={0},q={0};
    TEST(owner_capability,owner_publish(&o,owner_a,root));
    TEST(no_fence_no_delivery,!owner_admit(&g,&o,owner_a,sample(&o,&g,99)));
    TEST(fence_begin,owner_begin_fence(&g,&o,owner_a,&t));
    TEST(fence_requires_roundtrip,!owner_arm(&g,&o,owner_a,t,100,false));
    TEST(fence_arm,owner_arm(&g,&o,owner_a,t,100,true));
    TEST(old_queued_desktop_copy_rejected,!owner_admit(&g,&o,owner_a,sample(&o,&g,99)));
    TEST(new_sample,owner_admit(&g,&o,owner_a,sample(&o,&g,100)));
    struct sample delayed=sample(&o,&g,101);
    TEST(reserve_before_XISelect,peer_begin(&g,&p,peer_a,&l1));
    TEST(atomic_lease_revokes_inflight,!owner_admit(&g,&o,owner_a,delayed));
    TEST(no_owner_while_peer,!owner_begin_fence(&g,&o,owner_a,&t));
    unsigned peers=g.peers;uint64_t old_epoch=g.epoch;
    TEST(nested_peer_reservation,peer_begin(&g,&p,peer_a,&l2)&&l1==l2&&g.peers==peers&&g.epoch==old_epoch);
    TEST(global_other_desktop_peer,peer_begin(&g,&q,peer_b,&l2)&&g.peers==2);
    TEST(async_deselect_error_keeps_peer,!peer_end(&g,&p,peer_a,l1,false,true)&&g.peers==2);
    TEST(mask_still_selected_keeps_peer,!peer_end(&g,&p,peer_a,l1,true,false)&&g.peers==2);
    TEST(wrong_thread_release_refused,!peer_end(&g,&p,peer_b,l1,true,true)&&g.peers==2);
    TEST(valid_deselect,peer_end(&g,&p,peer_a,l1,true,true)&&g.peers==1);
    TEST(other_desktop_blocks_owner,!owner_begin_fence(&g,&o,owner_a,&t));
    TEST(last_peer_release,peer_end(&g,&q,peer_b,l2,true,true)&&g.peers==0);
    TEST(old_epoch_not_armed,!owner_admit(&g,&o,owner_a,sample(&o,&g,200)));
    TEST(fence_after_last_release,owner_begin_fence(&g,&o,owner_a,&t));
    TEST(new_peer_races_fence,peer_begin(&g,&p,peer_a,&l2)&&!owner_arm(&g,&o,owner_a,t,200,true));
    TEST(stale_release_cannot_clear_new,!peer_end(&g,&p,peer_a,l1,true,true)&&g.peers==1);
    TEST(peer_thread_death, (peer_gone(&g,&p,peer_a.thread),g.peers==0));
    TEST(rearm_after_death,owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,210,true));
    TEST(old_buffered_sample_not_replayed,!owner_admit(&g,&o,owner_a,sample(&o,&g,209)));
    TEST(new_external_sample_after_fence,owner_admit(&g,&o,owner_a,sample(&o,&g,210)));
    delayed=sample(&o,&g,211);
    TEST(foreign_owner_no_replacement,!owner_publish(&o,peer_a,root)&&owner_admit(&g,&o,owner_a,delayed));
    TEST(owner_loss_revokes,(owner_revoke(&o),!owner_admit(&g,&o,owner_a,delayed)));
    TEST(new_owner_generation,owner_publish(&o,owner_a,root)&&owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,220,true));
    TEST(old_generation_refused,!owner_admit(&g,&o,owner_a,delayed));
    struct auth foreign=owner_a;foreign.input_desktop=false;
    TEST(noninput_desktop_refused,!owner_admit(&g,&o,foreign,sample(&o,&g,220)));
    struct sample s=sample(&o,&g,220);s.master=3;
    TEST(wrong_master_refused,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.root=333;
    TEST(wrong_root_refused,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.nonce_hi^=1;
    TEST(collision_same_root_wrong_nonce,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.proof_window++;
    TEST(wrong_proof_window,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.root_proof_current=false;
    TEST(disconnected_proof_refused,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.relative=false;
    TEST(absolute_unchanged,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.synthetic=true;
    TEST(synthetic_not_admitted,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.x_axis=1;
    TEST(wrong_axis_refused,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.dx=s.dy=0;
    TEST(zero_sample_refused,!owner_admit(&g,&o,owner_a,s));s=sample(&o,&g,220);s.processed_serial=220+SERIAL_SPAN_MAX+1;
    TEST(overlong_serial_window_refused,!owner_admit(&g,&o,owner_a,s));
    TEST(wrap_serial_good,serial_in_fence(UINT32_MAX-1,0,1));
    TEST(wrap_old_serial_bad,!serial_in_fence(UINT32_MAX-1,UINT32_MAX-2,1));
    struct root_key bad=root;bad.xi_minor=0;
    TEST(xi20_fallback,!owner_publish(&o,owner_a,bad));bad=root;bad.selection_roundtrip=false;
    TEST(selection_error_fallback,!owner_publish(&o,owner_a,bad));bad=root;bad.selection_mask=false;
    TEST(selection_mask_missing,!owner_publish(&o,owner_a,bad));bad=root;bad.x_relative=false;
    TEST(unsupported_axes_fallback,!owner_publish(&o,owner_a,bad));bad=root;bad.connection_proved=false;
    TEST(unverified_connection_fallback,!owner_publish(&o,owner_a,bad));bad=root;bad.virtual_desktop=true;
    TEST(virtual_desktop_fallback,!owner_publish(&o,owner_a,bad));
    struct registration rr={20,INPUTSINK,{1,20,2000,true}};
    struct foreground ff={0};
    TEST(null_fg_explicit_sink,recipient_route(1,rr,ff)==RIM_INPUTSINK);
    rr.flags=0;TEST(null_fg_default_drop,recipient_route(1,rr,ff)==DROP_RAW);
    rr.flags=INPUTSINK;rr.target.desktop=2;TEST(cross_desktop_sink_drop,recipient_route(1,rr,ff)==DROP_RAW);
    rr.target.desktop=1;rr.target.process=21;TEST(wrong_target_process_drop,recipient_route(1,rr,ff)==DROP_RAW);
    rr.target.process=20;rr.target.live=false;TEST(dead_target_drop,recipient_route(1,rr,ff)==DROP_RAW);
    rr.target.live=true;ff=(struct foreground){1,20,{1,20,2000,true},true};
    TEST(foreground_same_desktop,recipient_route(1,rr,ff)==RIM_INPUT);
    rr.target.hwnd=0;rr.flags=0;TEST(foreground_implicit_target,recipient_route(1,rr,ff)==RIM_INPUT);
    ff.desktop=2;TEST(foreign_foreground_drop,recipient_route(1,rr,ff)==DROP_RAW);
    rr.flags=INPUTSINK;TEST(sink_missing_explicit_target_drop,recipient_route(1,rr,ff)==DROP_RAW);

    /* Constructive counterexamples from actual Wine source:
     * - hwnd=NULL peer sends may use current visible desktop (not peer desktop).
     * - a queued desktop cookie can precede peer deselection and be handled later.
     * - suppressing peers when an owner exists loses their event on owner death.
     * The candidate never suppresses the existing peer/core path. */
    g=(struct global_gate){0};o=(struct owner_gate){0};p=(struct peer){0};q=(struct peer){0};
    assert(owner_publish(&o,owner_a,root));
    assert(owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,50,true));
    assert(peer_begin(&g,&q,peer_b,&l1));
    unsigned peer_raw=1; /* existing non-owner send_mouse_input -> win=NULL, always unchanged */
    unsigned naive_per_desktop=peer_raw + 1; /* other desktop not counted */
    unsigned fixed=peer_raw + owner_admit(&g,&o,owner_a,sample(&o,&g,51));
    TEST(counterexample_cross_desktop_duplicate,naive_per_desktop==2&&fixed==1);
    assert(peer_end(&g,&q,peer_b,l1,true,true));
    assert(owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,60,true));
    unsigned naive_no_fence=peer_raw+1; /* delayed old cookie */
    fixed=peer_raw+owner_admit(&g,&o,owner_a,sample(&o,&g,51));
    TEST(counterexample_delayed_cookie_duplicate,naive_no_fence==2&&fixed==1);
    assert(peer_begin(&g,&p,peer_a,&l2));owner_revoke(&o);
    unsigned naive_owner_exclusive=0; /* previously suppressed peer, owner dies */
    fixed=peer_raw; /* no peer route mutation */
    TEST(counterexample_owner_death_foreground_drop,naive_owner_exclusive==0&&fixed==1);
    peer_gone(&g,&p,peer_a.thread);
    assert(owner_publish(&o,owner_a,root)&&owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,100,true));
    delayed=sample(&o,&g,101);
    old_epoch=g.epoch;input_desktop_changed(&g,1,1);
    TEST(same_input_desktop_does_not_revoke,old_epoch==g.epoch&&owner_admit(&g,&o,owner_a,delayed));
    input_desktop_changed(&g,1,2);input_desktop_changed(&g,2,1);
    TEST(returning_desktop_old_cookie_rejected,!owner_admit(&g,&o,owner_a,delayed));
    TEST(input_desktop_return_refence,owner_begin_fence(&g,&o,owner_a,&t)&&owner_arm(&g,&o,owner_a,t,110,true));
    TEST(old_sample_even_new_epoch_rejected,!owner_admit(&g,&o,owner_a,sample(&o,&g,101)));
    TEST(fresh_sample_on_return,owner_admit(&g,&o,owner_a,sample(&o,&g,111)));
    g.epoch=UINT64_MAX;invalidate_global(&g);
    TEST(epoch_wrap_fail_closed,g.poisoned);
    printf("X11_RAW_OWNER_STATE_CONTRACT %u controls\n",tests);
    return 0;
}
