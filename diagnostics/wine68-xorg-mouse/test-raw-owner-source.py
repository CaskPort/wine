#!/usr/bin/env python3
"""Fail-closed exact source assumptions for the standalone X11 owner prototype."""
import hashlib,pathlib,re,sys
p=pathlib.Path(sys.argv[1])
pins={
'dlls/winex11.drv/mouse.c':'b1cdf7bcca5345bace9a7ffd0aa64f8f9d9a7af960e5ec7c1acc852ac3b83053',
'dlls/winex11.drv/event.c':'82eb7191b58baebcb669526d5af4bfe3ba70e7af373f2ef3d9cabda6093715e8',
'dlls/winex11.drv/window.c':'b99ae4796f3c758f73734b82e3e4704c9970ab40baf2d726ba909746fa9f9025',
'dlls/winex11.drv/x11drv_main.c':'c3dd6c429966d432b288179befe9ddcf4222d375bd78674ba2c9966fc5b7954c',
'dlls/winex11.drv/desktop.c':'e5243339601a48b89e3c8dcf3a81541237726a95c82f8488a3d3c2e97ac1e279',
'dlls/winex11.drv/x11drv.h':'e940f1a325a599df57b91251ff4c04df15d8ebb07c7669328acf7a9d88f734f0',
'server/queue.c':'f26b438d8ea879b7a0f2014bcdeed8321b320871f5b65bde70bbb920a96fb2b9',
'server/winstation.c':'ad1b0cf08ffd368ccf4700d5d79b5652600149171cf843ee596ec763cf8404d4',
'server/window.c':'b07da3134b70f3fa7abe1123aa008f0b95e1d629e865aa998a616feb4aff3998',
'server/user.h':'e9afefb6022434f8922a19f9ac7296db54babe666caa5360fa699beddddc7189',
'server/thread.h':'8cb54b555493cf5a169322781310eb0b33c7712487955b7fc2e9be18baad7475',
}
src={}
for name,digest in pins.items():
    data=(p/name).read_bytes();assert hashlib.sha256(data).hexdigest()==digest,name
    src[name]=data.decode()
def fn(name,key):
    s=src[name]
    # Explicit definition start, not callsite or comment.
    starts=[x for x in re.finditer(r'(?m)^(?:static )?[^ \t\n/*][^\n]*\b'+key+r'\(',s) if not s[x.start():s.index('\n',x.start())].rstrip().endswith(';')]
    assert len(starts)==1,(key,len(starts))
    start=starts[0].start();i=s.index('{',start);j=i+1;depth=1
    while depth:depth+=(s[j]=='{')-(s[j]=='}');j+=1
    return s[start:j]
mouse='dlls/winex11.drv/mouse.c';evt='dlls/winex11.drv/event.c';win='dlls/winex11.drv/window.c'
q='server/queue.c';ws='server/winstation.c';sw='server/window.c'
en=src[mouse][src[mouse].index('void x11drv_xinput2_enable('):src[mouse].index('void x11drv_xinput2_disable(')]
# The non-XInput build has a second empty definition. Exact first implementation is pinned above.
dis=src[mouse][src[mouse].index('void x11drv_xinput2_disable('):src[mouse].index('void x11drv_xinput2_init(')]
assert en.index('if (data->root_window_users++) return;')<en.index('XISetMask( data->root_mask, XI_RawMotion )')<en.index('pXISelectEvents(')
assert dis.index('if (--data->root_window_users) return;')<dis.index('XIClearMask( data->root_mask, XI_RawMotion )')<dis.index('pXISelectEvents(')
assert 'if (thread_data->xinput2_rawinput) return;' in dis
assert src[mouse].count('XISetMask( data->root_mask, XI_RawMotion )')==1
assert src[mouse].count('XIClearMask( data->root_mask, XI_RawMotion )')==1
assert 'x11drv_xinput2_enable( event->display, DefaultRootWindow( event->display ) );' in fn(evt,'X11DRV_FocusIn')
assert 'x11drv_xinput2_disable( event->display, DefaultRootWindow( event->display ) );' in fn(evt,'X11DRV_FocusOut')
assert 'XCloseDisplay( data->display );' in fn('dlls/winex11.drv/x11drv_main.c','X11DRV_ThreadDetach')
assert 'if (hwnd == NtUserGetDesktopWindow())' in fn(win,'X11DRV_CreateWindow')
assert 'data->xinput2_rawinput = TRUE;' in fn(win,'X11DRV_CreateWindow')
assert 'xinput2_enable( data->display, DefaultRootWindow( data->display ) )' in fn(win,'X11DRV_CreateWindow')
assert 'event->deviceid != thread_data->xinput2_pointer' in fn(mouse,'map_raw_event_coords_to_input')
assert 'event->deviceid != thread_data->xinput2_pointer' in fn(mouse,'map_raw_event_coords')
assert 'send_mouse_input( NULL, pt, 0, 0, time, &raw );' in fn(mouse,'X11DRV_RawMotion')
assert 'NtUserSendHardwareInput( hwnd, SEND_HWMSG_RAWINPUT, &input, (LPARAM)raw );' in fn(mouse,'send_mouse_input')
assert 'if (!win || !(thread = get_window_thread( win )))' in fn(q,'get_hardware_input_desktop')
assert 'return get_input_desktop( winstation );' in fn(q,'get_hardware_input_desktop')
assert 'process != raw_msg->foreground->process' in fn(q,'queue_rawinput_message')
assert 'msg->win    = device->target;' in fn(q,'queue_rawinput_message')
assert 'if (!(win = msg->win) && input) win = input_shm->focus;' in fn(q,'find_hardware_message_window')
assert 'if (old_desktop == new_desktop) return 1;' in fn(ws,'set_input_desktop')
assert 'winstation->input_desktop = new_desktop' in fn(ws,'set_input_desktop')
assert 'win->thread = NULL;' in fn(sw,'detach_window_thread')
assert 'if (!win || !win->thread) return NULL;' in fn(sw,'get_window_thread')
assert 'root_window = win;' in fn('dlls/winex11.drv/desktop.c','X11DRV_init_desktop')
print('X11_RAW_OWNER_SOURCE_ASSUMPTIONS_PASS 11 exact source files')
