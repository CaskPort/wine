#!/usr/bin/env python3
"""Reject startup-only, missing native witness, wrong flag, ABI and incomplete capture."""
import json,sys,unittest
from pathlib import Path
from hotplug import STEAM,require
from importlib.util import spec_from_file_location,module_from_spec
spec=spec_from_file_location('wine_lane',Path(__file__).with_name('wine-lane.py'))
m=module_from_spec(spec);spec.loader.exec_module(m)

def native(row,action):
    require(row=={'action':action,'syspath':STEAM.decode(),'devnode':'/dev/input/event0','udev':True,'inotify':True,'present':action=='add'},'wrong native row')

def events(path):return [json.loads(line) for line in path.read_text().splitlines()]

def preflight(rows):
    require(len(rows)==3 and rows[0]=={'startup':'PAD_ONLY'},'native control missing')
    for row,action in zip(rows[1:],('add','remove')):native(row,action)

def lane(log,rows,abi,mode):
    require(len(rows)==6 and rows[0]=={'stage':'startup-native','present':False,'abi':abi,'mode':mode},'bad native startup')
    require(rows[1]['stage']=='startup-wine' and rows[3]['stage']=='wine-add','wrong stage order')
    start,added=rows[1]['offset'],rows[3]['offset']
    require(0<start<added<=len(log),'bad offsets')
    m.check_start(log[:start],abi);m.check_add(log[start:added],mode)
    for row,action in ((rows[2],'add'),(rows[4],'remove')):
        require(row['stage']=='native-'+action,'wrong native stage');native({k:v for k,v in row.items() if k!='stage'},action)
    # Final stage is separate from remove observation, checked by file oracle.
    if mode=='one':require(rows[5]['stage']=='wine-untracked-remove' and added<rows[5]['offset']<=len(log) and m.REMOVE in log[added:rows[5]['offset']],'no ignored-node remove witness')
    else:require(rows[5]=={'stage':'wine-remove-not-asserted'},'wrong remove scope')
    require(log.splitlines().count('HOTPLUG_PE_EXIT_OK')==1 and (m.NO if mode=='unset' else m.YES) not in log,'wrong final PE/filter result')

def actual(root):
    for abi in (32,64):
        for mode in ('unset','one'):
            p=root/f'pe{abi}-{mode}';rows=events(p/'events.jsonl')
            require(rows[-1]=={'stage':'complete','result':'PASS','scope':'post-startup synthetic filter only'},'completion marker missing')
            require((p/'exit.txt').read_text().strip()=='0' and 'PRIVATE_SERVER_QUIESCED' in (p/'cleanup.log').read_text(),'exit/cleanup missing')
            status=json.loads((p/'wine.log.status').read_text());require(status['capture_complete'] and status['producer_raw']==0,'bad capture completion')
            lane(m.content(p/'wine.log'),rows[:-1],abi,mode)

def selftest():
    def ev(action):return {'action':action,'syspath':STEAM.decode(),'devnode':'/dev/input/event0','udev':True,'inotify':True,'present':action=='add'}
    rows=[{'startup':'PAD_ONLY'},ev('add'),ev('remove')];preflight(rows)
    count=0
    def red(fn):
        nonlocal count
        try:fn()
        except (RuntimeError,KeyError):count+=1;return
        raise AssertionError('negative accepted')
    red(lambda:preflight(rows[:-1]))
    red(lambda:preflight([rows[0],{**rows[1],'udev':False},*rows[2:]]))
    red(lambda:preflight([*rows[:2],{**rows[2],'inotify':False}]))
    red(lambda:preflight([*rows,ev('add')]))  # same-node re-add is not this test's scope
    for abi in (32,64):
        for mode in ('unset','one'):
            start='\n'.join(['sdl_bus_init could not find symbol SDL_GetError','bus_main_thread L"SDL" bus init returned status 0xc0000001',m.SCAN,m.PAD,m.READY,f'HOTPLUG_PE{abi}_READY',''])
            add='\n'.join([m.ADD,m.YES if mode=='unset' else m.NO,'']);removed=(m.REMOVE+'\n') if mode=='one' else ''
            log=start+add+removed+'HOTPLUG_PE_EXIT_OK\n'
            rec=[{'stage':'startup-native','present':False,'abi':abi,'mode':mode},{'stage':'startup-wine','offset':len(start)}, {'stage':'native-add',**ev('add')},{'stage':'wine-add','offset':len(start+add)},{'stage':'native-remove',**ev('remove')}, {'stage':'wine-untracked-remove','offset':len(start+add+removed)} if mode=='one' else {'stage':'wine-remove-not-asserted'}]
            lane(log,rec,abi,mode)
            red(lambda:lane(log.replace(m.ADD,'X'*len(m.ADD)),rec,abi,mode))
            red(lambda:lane(log.replace(m.YES if mode=='unset' else m.NO,m.NO if mode=='unset' else m.YES),rec,abi,mode))
            red(lambda:lane(log.replace(f'PE{abi}_READY',f'PE{96-abi}_READY'),rec,abi,mode))
            red(lambda:lane(log,[*rec[:2],{**rec[2],'inotify':False},*rec[3:]],abi,mode))
            red(lambda:lane(log,[rec[0],{**rec[1],'offset':len(start+add)},*rec[2:]],abi,mode))
    print('HOTPLUG_ORACLE_CONTROLS PASS native and four live synthetic positives; negatives='+str(count))

if __name__=='__main__':
    selftest()
    if len(sys.argv)>1:preflight(events(Path(sys.argv[1])))
    if len(sys.argv)>2:actual(Path(sys.argv[2]));print('HOTPLUG_ACTUAL_EVIDENCE PASS PE32 PE64 unset and one')
