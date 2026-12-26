#!/usr/bin/env python3
"""Exercise the exact C allocator and source selection from an applied Wine tree."""
import pathlib
import subprocess
import tempfile
import sys

root = pathlib.Path(sys.argv[1])
queue = (root / 'server/queue.c').read_text()
start = queue.index('struct pointer\n{')
end = queue.index('static void queue_mouse_message_from_pointer', start)
allocator = queue[start:end]
start = queue.index('    if (wayland || input->hw.msg == WM_POINTERDOWN')
end = queue.index('    if (!(msg = alloc_hardware_message', start)
dispatch = queue[start:end]
start = queue.index('static int track_mouse_message_from_pointer(')
end = queue.index('static void queue_pointer_message(', start)
cleanup = queue[start:end]
start = queue.index('void free_window_pointers(')
end = queue.index('void free_pointers(', start)
window_cleanup = queue[start:end]
user = (root/'server/user.c').read_text()
start = user.index('user_handle_t get_user_full_handle(')
end = user.index('\n}',start)+2
full_handle = user[start:end] + '\n'
wayland = (root / 'dlls/winewayland.drv/wayland_touch.c').read_text()
start = wayland.index('static void send_touch_input(')
end = wayland.index('static struct wayland_touch_point *find_touch_point', start)
driver = wayland[start:end]
source = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include "wine/list.h"
typedef unsigned int user_handle_t;
typedef unsigned int UINT;
struct timeout_user { int unused; };
typedef struct { struct { int x, y; } cursor; } desktop_shm_t;
struct desktop { struct list pointers; desktop_shm_t *shared; };
union hw_input { struct { uint64_t wparam; unsigned int msg; } hw; };
static void *mem_alloc(size_t n) { return malloc(n); }
static unsigned int removed_timeouts;
static void remove_timeout_user(struct timeout_user *t) { (void)t; ++removed_timeouts; }
#define LOWORD(a) ((uint16_t)(a))
#define HIWORD(a) ((uint16_t)((uint32_t)(a) >> 16))
#define MAKELONG(a,b) ((uint32_t)(uint16_t)(a) | ((uint32_t)(uint16_t)(b) << 16))
#define INPUT_HARDWARE 2
#define SEND_HWMSG_TOUCH_ID 8
typedef struct { unsigned int type; struct { unsigned int uMsg; uint16_t wParamL, wParamH; } hi; } INPUT;
struct wayland_touch_point { int32_t id; unsigned int focused_hwnd; unsigned int xy; };
static unsigned int received_id;
static void NtUserSendHardwareInput(unsigned int hwnd, unsigned int flags, INPUT *input, unsigned int xy)
{
    assert(hwnd == 41 && flags == SEND_HWMSG_TOUCH_ID && xy == 29);
    assert(input->type == INPUT_HARDWARE && input->hi.uMsg == 0x246);
    received_id = ((uint32_t)input->hi.wParamH << 16) | input->hi.wParamL;
}
''' + allocator + driver + r'''
#define WM_POINTERUPDATE 0x245
#define WM_POINTERDOWN 0x246
#define WM_POINTERUP 0x247
#define WM_POINTERLEAVE 0x24a
#define POINTER_MESSAGE_FLAG_INRANGE 2
#define POINTER_MESSAGE_FLAG_INCONTACT 4
#define POINTER_MESSAGE_FLAG_NEW 1
struct pointer_state { unsigned int pointer_id, pointer_win; int x, y, button_msg_sent, cursor_pos_updated; };
struct thread_input { struct pointer_state pointer_state; struct desktop *desktop; };
struct msg_queue { struct thread_input *input; };
struct thread { unsigned int process; struct msg_queue *queue; };
static struct thread owner = {.process=1}, alien = {.process=2}, *current = &owner;
static struct thread *get_window_thread(unsigned int win)
{
    if (win >> 16 && (win >> 16) != 1) return NULL;
    win &= 65535;
    return win == 41 || win == 42 ? &owner : (win == 43 ? &alien : NULL);
}
typedef struct { unsigned int full; } user_entry_t;
static user_entry_t ue[3] = {{0x10029},{0x1002a},{0x1002b}};
static const user_entry_t *handle_to_entry(unsigned int handle)
{ return handle >= 41 && handle <= 43 ? &ue[handle-41] : NULL; }
static unsigned int entry_to_handle(const user_entry_t *e) { return e->full; }
''' + full_handle + r'''
static void release_object(struct thread *t) { (void)t; }
#define WM_MOUSEMOVE 0x200
#define WM_LBUTTONDOWN 0x201
#define WM_LBUTTONUP 0x202
static unsigned int mouse_up, mouse_down, mouse_move;
static unsigned int get_tick_count(void) { return 1; }
static void queue_mouse_message_from_pointer(struct desktop *desktop, unsigned int message, int x, int y, user_handle_t win, unsigned int time)
{
    (void)desktop;(void)x;(void)y;(void)win;(void)time;
    if (message == WM_MOUSEMOVE) ++mouse_move;
    else if (message == WM_LBUTTONDOWN) ++mouse_down;
    else if (message == WM_LBUTTONUP) ++mouse_up;
}
''' + cleanup + window_cleanup + r'''
static unsigned int count_events;
static void queue_pointer_message(struct pointer *p, int repeated)
{
    assert(!repeated); ++count_events;
    assert(LOWORD(p->input.hw.wparam) == p->id && p->id > 1);
    if (p->input.hw.msg == WM_POINTERUP) destroy_pointer(p);
}
static void inject(struct desktop *desktop, user_handle_t win, int wayland, const union hw_input *input)
{
    struct pointer *pointer;
''' + dispatch + r'''
}
static void wire(struct desktop *desktop, unsigned int win, unsigned int msg, uint32_t id)
{
    union hw_input in = {.hw = {.wparam = id, .msg = msg}}; inject(desktop, win, 1, &in);
}

int main(void)
{
    struct desktop a, b;
    desktop_shm_t shm = {0};
    struct thread_input ti = {.desktop=&a};
    struct msg_queue mq = {.input=&ti};
    struct timeout_user timeout;
    struct pointer *p[9], *q;
    struct pointer *full;
    struct wayland_touch_point touch = {.focused_hwnd = 41, .xy = 29};
    unsigned int i, j;
    const uint32_t inputs[] = {0,1,7,65536,65534,65535,0xfffffffe,0xffffffff,0x80000000};
    a.shared=&shm; owner.queue=&mq;
    list_init(&a.pointers);
    list_init(&b.pointers);
    for (i=0; i<9; i++)
    {
        touch.id = (int32_t)inputs[i];
        send_touch_input(&touch, 0x246);
        assert(received_id == inputs[i]);
        p[i] = find_source_pointer(&a, 41, received_id, 1, 1);
        assert(p[i] && p[i]->id > 1 && p[i]->id <= 65535);
        assert(find_source_pointer(&a, 41, received_id, 1, 0) == p[i]);
        assert(find_pointer_from_id(&a, p[i]->id) == p[i]);
        for(j=0; j<i; j++) assert(p[j]->id != p[i]->id);
    }
    q = find_source_pointer(&a, 42, 0, 1, 1);
    assert(q && q->id != p[0]->id);
    destroy_pointer(q);
    q = find_source_pointer(&b, 41, 0, 1, 1);
    assert(q && find_source_pointer(&b, 41, 0, 1, 0) == q);
    destroy_pointer(q);
    q = find_source_pointer(&a, 0, p[0]->id, 0, 1);
    assert(q && q->id != p[0]->id);
    assert(find_source_pointer(&a, 100, p[0]->id, 0, 0) == q);
    destroy_pointer(q);
    q = find_source_pointer(&a, 0, 0, 0, 1);
    assert(q && q->id == 0); destroy_pointer(q);
    q = find_source_pointer(&a, 0, 1, 0, 1);
    assert(q && q->id == 1); destroy_pointer(q);
    q = find_source_pointer(&a, 0, 65500, 0, 1);
    assert(q && q->id == 65500);
    destroy_pointer(q);
    destroy_pointer(p[0]);
    assert(!find_source_pointer(&a, 41, 0, 1, 0));
    p[0] = find_source_pointer(&a, 41, 0, 1, 1);
    assert(p[0] && p[0]->id > 1);
    for(i=0;i<9;i++) destroy_pointer(p[i]);
    assert(list_empty(&a.pointers) && list_empty(&b.pointers));
    /* Exact queue dispatch: duplicate and stale IDs do not allocate or emit;
     * alien windows rejected; device loss drops allocation without UP. */
    wire(&a,41,WM_POINTERUPDATE,0); assert(!count_events);
    wire(&a,41,WM_POINTERDOWN,0); assert(count_events == 1);
    q = find_source_pointer(&a,0x10029,0,1,0); assert(q);
    assert(HIWORD(q->input.hw.wparam) == 7);
    wire(&a,41,WM_POINTERDOWN,0); assert(count_events == 1);
    wire(&a,42,WM_POINTERDOWN,0); assert(count_events == 2);
    assert(find_source_pointer(&a,0x1002a,0,1,0)->id != q->id);
    wire(&a,43,WM_POINTERDOWN,0); assert(count_events == 2);
    wire(&a,0,WM_POINTERDOWN,0); assert(count_events == 2);
    wire(&a,0x10029,WM_POINTERUPDATE,0); assert(count_events == 3 && HIWORD(q->input.hw.wparam) == 6);
    wire(&a,41,WM_POINTERUP,0); assert(count_events == 4 && !find_source_pointer(&a,0x10029,0,1,0));
    wire(&a,41,WM_POINTERUP,0); assert(count_events == 4);
    q=find_source_pointer(&a,0x1002a,0,1,0); assert(q);
    q->timeout=&timeout;
    ti.pointer_state.pointer_id=q->id;
    ti.pointer_state.button_msg_sent=0;
    wire(&a,42,WM_POINTERLEAVE,0);
    assert(count_events == 4 && list_empty(&a.pointers) && removed_timeouts == 1);
    assert(ti.pointer_state.pointer_id == ~0u && !mouse_down && !mouse_up && !mouse_move);
    wire(&a,42,WM_POINTERDOWN,0);
    q=find_source_pointer(&a,0x1002a,0,1,0); assert(q);
    ti.pointer_state.pointer_id=q->id;
    ti.pointer_state.button_msg_sent=1; ti.pointer_state.pointer_win=42;
    wire(&a,42,WM_POINTERLEAVE,0);
    assert(count_events == 5 && list_empty(&a.pointers));
    assert(ti.pointer_state.pointer_id == ~0u && !mouse_down && mouse_up == 1);

    wire(&a,41,WM_POINTERDOWN,0); wire(&a,42,WM_POINTERDOWN,0);
    free_window_pointers(&a,0x10029);
    assert(!find_source_pointer(&a,0x10029,0,1,0));
    assert(find_source_pointer(&a,0x1002a,0,1,0));
    free_window_pointers(&a,0x1002a);
    assert(list_empty(&a.pointers));
    full = calloc(65534, sizeof(*full)); assert(full);
    for(i=0;i<65534;i++) {full[i].id = i+2; list_add_tail(&a.pointers, &full[i].entry);}
    assert(!allocate_pointer_id(&a));
    list_remove(&full[65533].entry);
    assert(allocate_pointer_id(&a) == 65535);
    free(full);
    puts("PASS: signed full wire IDs, desktop/client scope, legacy collision, stale/reuse, duplicate down, invalid/alien window, pending teardown without click, promoted teardown releases existing DOWN, timer cleanup, full window generation and per-window destruction, exhaustion/wrap");
}
'''
with tempfile.TemporaryDirectory() as tmp:
    c = pathlib.Path(tmp) / 'test.c'
    binary = pathlib.Path(tmp) / 'test'
    c.write_text(source)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I'+str(root/'include'),str(c),'-o',str(binary)],check=True)
    subprocess.run([str(binary)],check=True)
