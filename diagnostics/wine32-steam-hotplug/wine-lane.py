#!/usr/bin/env python3
"""Drive live PE plus independent native testbed actions; exact-prefix cleanup."""
import json,os,re,subprocess as sp,sys,time
from pathlib import Path
from hotplug import Fixture, require, BASE

SCAN='build_initial_deviceset_direct Initial enumeration of /dev/input/event*'
READY='bus_main_thread L"UDEV" main loop started'
PAD='evdev "/dev/input/event1": deferring'
YES='evdev "/dev/input/event0": detected steam input virtual controller'
NO='evdev "/dev/input/event0": ignoring steam input virtual controller'
ADD='maybe_add_devnode Considering /dev/input/event0...'
REMOVE='failed to find device for path /dev/input/event0'


def content(log):
    if not log.exists():return ''
    require(log.stat().st_size<=12*1024*1024,'capture exceeds cap')
    return log.read_text(errors='replace').replace('\r','')


def check_start(text,abi):
    require(text.count(SCAN)==1 and text.count(READY)==1 and text.count(PAD)==1,
            'direct startup scan/loop/ordinary-pad witness missing')
    require(ADD not in text and YES not in text and NO not in text,'Steam was present at startup')
    require(text.splitlines().count(f'HOTPLUG_PE{abi}_READY')==1 and
            text.index(SCAN)<text.index(READY)<text.index(f'HOTPLUG_PE{abi}_READY'), 'PE readiness order invalid')
    require(f'HOTPLUG_PE{96-abi}_READY' not in text,'wrong PE ABI')
    require('bus_main_thread L"UDEV" bus init returned status' not in text,'UDEV init failed')
    require('sdl_bus_init could not find symbol SDL_GetError' in text and
            'bus_main_thread L"SDL" bus init returned status 0xc0000001' in text,'forced SDL fallback missing')


def check_add(text,mode):
    expected,opposite=(YES,NO) if mode=='unset' else (NO,YES)
    require(ADD in text and expected in text and text.index(ADD)<text.index(expected),'actual post-startup direct filter missing')
    require(opposite not in text,'wrong Steam filter')
    if mode=='one': require('lnxev_device_create' not in text,'ignored node entered device creation')


def wait_for(log,proc,predicate,seconds):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        text=content(log)
        if predicate(text):return text
        require(proc.poll() is None and not log.with_suffix(log.suffix+'.exit').exists(),'Wine exited before event witness')
        time.sleep(.05)
    raise RuntimeError('timed out waiting for actual trace')


def main():
    install,work,prefix,lane=map(Path,sys.argv[1:5]);abi=int(sys.argv[5]);mode=sys.argv[6]
    require(abi in (32,64) and mode in ('unset','one'),'invalid lane')
    require(os.environ['WINEPREFIX']==str(prefix) and prefix.parent==work and prefix.is_dir(), 'wrong prefix')
    require(work.parent==Path(os.environ['RUNNER_TEMP']) and (work/'failed/libSDL2-2.0.so.0').is_file(),'wrong workdir')
    require('PROTON_NO_STEAMINPUT' not in os.environ,'parent Steam flag must not leak')
    bed=Fixture();proc=None;clean=False;rc=1
    log=lane/'wine.log';marker=work/'unknown-server-state';stop=work/f'stop-{abi}-{mode}'
    events=lane/'events.jsonl'
    def note(row):
        with events.open('a') as f:f.write(json.dumps(row,sort_keys=True)+'\n')
    try:
        env=os.environ.copy();env['LD_LIBRARY_PATH']=str(work/'failed')
        if mode=='one':env['PROTON_NO_STEAMINPUT']='1'
        require(not stop.exists() and not marker.exists(),'stale lane state')
        note({'stage':'startup-native','present':False,'abi':abi,'mode':mode})
        marker.touch(exist_ok=False)
        proc=sp.Popen([sys.executable,'-B',str(Path(__file__).with_name('capture-live.py')),str(log),str(12*1024*1024),'95','45','--',
                      str(install/'bin/wine'),str(work/f'hold{abi}.exe'),'Z:'+str(stop).replace('/','\\')],env=env)
        start=wait_for(log,proc,lambda s:f'HOTPLUG_PE{abi}_READY' in s and s.endswith('\n') and READY in s,25)
        check_start(start,abi)
        note({'stage':'startup-wine','offset':len(start)})
        first=bed.event('add');note({'stage':'native-add',**first})
        added=wait_for(log,proc,lambda s:(YES if mode=='unset' else NO) in s[len(start):],15)
        check_add(added[len(start):],mode)
        # Log bytes are ASCII aside from incidental Wine text; offsets below are
        # normalized character offsets, as recomputed by the same reader.
        note({'stage':'wine-add','offset':len(added)})
        # In the unset lane the synthetic device can enter the bus list even
        # without evdev ioctl emulation. Native removal is exact; do not assert
        # Windows PnP removal. In the ignored lane Wine must have no tracked node.
        removed=bed.event('remove');note({'stage':'native-remove',**removed})
        if mode=='one':
            after=wait_for(log,proc,lambda s:REMOVE in s[len(added):],10)
            note({'stage':'wine-untracked-remove','offset':len(after)})
        else:
            note({'stage':'wine-remove-not-asserted'})
        # Avoid conflating asynchronous PnP removal/re-enumeration with filter
        # parity: same-node re-add is not tested by this libumockdev fixture.
        stop.touch(exist_ok=False)
        deadline=time.monotonic()+8
        exitfile=log.with_suffix('.log.exit')
        while not exitfile.exists() and time.monotonic()<deadline:time.sleep(.05)
        require(exitfile.exists() and json.loads(exitfile.read_text())['producer_raw']==0,'PE did not exit successfully')
        rc=0
    finally:
        if marker.exists():
            if not stop.exists():stop.touch(exist_ok=False)
            # Exact prior cleanup witness, outside preload but testbed remains
            # alive until it proves quiescence; no broad process termination.
            qenv={k:v for k,v in os.environ.items() if k not in ('LD_PRELOAD','UMOCKDEV_DIR','LD_LIBRARY_PATH')}
            q=sp.run([sys.executable,'-B',str(BASE/'quiesce.py'),str(install),str(work),str(prefix),str(lane/'cleanup.log')],env=qenv,timeout=25)
            clean=q.returncode==0 and not marker.exists()
        if proc is not None:
            if proc.wait(timeout=50)!=0:rc=1
        bed.close()
    require(clean and rc==0,'lane failed or server cleanup unproven')
    final=content(log)
    require(final.splitlines().count('HOTPLUG_PE_EXIT_OK')==1,'PE exit marker missing')
    require(json.loads(log.with_suffix('.log.status').read_text())['capture_complete'],'capture incomplete')
    require((NO if mode=='unset' else YES) not in final,'opposite mode observed')
    note({'stage':'complete','result':'PASS','scope':'post-startup synthetic filter only'})

if __name__=='__main__':main()
