#!/usr/bin/env python3
"""Exact source evidence: existing periodic timer moved to asynchronous mountmgr."""
from pathlib import Path
import sys

def req(ok,msg):
    if not ok:raise RuntimeError(msg)

def check(device,server,kernel,request,boot):
    x=device.split('diff --git a/dlls/mountmgr.sys/mountmgr.c',1)[1].split('diff --git ',1)[0]
    root=x.index('+    if (NtOpenKeyEx( &root, MAXIMUM_ALLOWED, &attr, 0 ))')
    wait=x.index('+        Sleep( 30000 );');flush=x.index('+        if (NtFlushKey( root ))')
    start=x.index('+    CloseHandle( CreateThread( NULL, 0, registry_flush_thread, thread, 0, NULL ));')
    req(root<wait<flush<start,'mountmgr async open/timer/flush order')
    r=server.split('diff --git a/server/registry.c',1)[1].split('diff --git ',1)[0]
    req('-static const timeout_t save_period = 30 * -TICKS_PER_SEC;' in r and '-    set_periodic_save_timer();' in r and '-static void periodic_save( void *arg )' in r and '-static void set_periodic_save_timer(void)' in r,'old server periodic save removal')
    req('+        if ((ret = save_registry_branch( &curr_data ))) goto done;' in kernel and '+        SERVER_START_REQ( flush_key_done )' in kernel,'client serialized registry write/ack')
    close=request.split('static void close_socket_timeout( void *arg )',1)[1].split('/* close the master socket',1)[0]
    req(close.index('flush_registry();')<close.index('exit( 0 );'),'server close still flushes')
    startsvc=boot.split('static BOOL start_services_process(void)',1)[1].split('static void set_wait_dialog_text',1)[0]
    req('WaitForMultipleObjects(2, wait_handles, FALSE, INFINITE)' in startsvc and 'svcctl_started_event' in startsvc,'boot waits service readiness')
    req(boot.index('start_services_process();')<boot.rindex('SetEvent( event );')<boot.rindex('return 0;'),'boot returns after service setup')
    req('RegFlushKey(' not in boot and 'NtFlushKey(' not in boot,'unexpected explicit boot persistence wait')

def files(root):
    paths=('patches/valve-device-input/0001-valve-device-input.patch','patches/valve-runtime-server/0001-valve-runtime-server.patch','patches/valve-kernel/0001-valve-kernel.patch','server/request.c','programs/wineboot/wineboot.c')
    return [(root/p).read_text() for p in paths]

if __name__=='__main__':
    data=files(Path(sys.argv[1]));check(*data)
    for i,old,new in [(0,'Sleep( 30000 );','Sleep( 1000 );'),(1,'-    set_periodic_save_timer();','+    set_periodic_save_timer();'),(2,'+        SERVER_START_REQ( flush_key_done )','+        SERVER_START_REQ( other )'),(3,'flush_registry();','/* removed */'),(4,'SetEvent( event );','NtFlushKey( root ); SetEvent( event );')]:
        bad=data.copy();bad[i]=bad[i].replace(old,new)
        try:check(*bad)
        except (ValueError,RuntimeError):pass
        else:raise RuntimeError('source negative accepted '+str(i))
    print('SOURCE_TIMER_CONTRACT_PASS exact async 30s replacement, natural close flush, boot return; five negative controls')
