"""Fixture-only WineBus registry selection and independent route assertions."""
import re

KEY=r'HKLM\System\CurrentControlSet\Services\WineBus\Devices\F123/C402'
FULL_KEY=r'HKEY_LOCAL_MACHINE\System\CurrentControlSet\Services\WineBus\Devices\F123/C402'
SELECTION=KEY+r' Hidraw=DWORD:1'
ADD=['reg.exe','add',KEY,'/v','Hidraw','/t','REG_DWORD','/d','1','/f']
QUERY=['reg.exe','query',KEY,'/v','Hidraw']

def validate_query(text):
    lines=text.splitlines()
    if not any(line.strip().casefold()==FULL_KEY.casefold() for line in lines):
        raise RuntimeError('Registry query missing exact fixture-only key')
    hits=[line for line in lines if re.match(r'^\s*Hidraw\s+',line,re.I)]
    if len(hits)!=1 or not re.fullmatch(r'\s*Hidraw\s+REG_DWORD\s+0x1\s*',hits[0],re.I):
        raise RuntimeError('Registry query did not confirm exact Hidraw DWORD 1')

def prepare(run_wine,run_server,check_quiescent):
    """Only configure the exact fixture key in the already-booted fresh prefix.
    Stop that generation before attaching the fixture; WineBus loads options
    at initialization, so never assume a registry change is live."""
    run_wine(ADD)
    validate_query(run_wine(QUERY))
    run_server('-k')
    run_server('-w')
    check_quiescent()

def validate_route(text,raw_node):
    lines=text.splitlines()
    # Reject actual old failure even when raw enumeration alone succeeded.
    if any(re.search(r'ignoring hidraw device f123:c402',line,re.I) for line in lines):
        raise RuntimeError('WineBus still rejected fixture hidraw device')
    if not any(re.search(r'trace:hid:load_device_options .*f123/c402: enabling hidraw',line,re.I)
               for line in lines):
        raise RuntimeError('Fresh WineBus generation did not load exact per-device registry selector')
    if not any('trace:hid:hidraw_device_create' in line and str(raw_node) in line and
               re.search(r'vid f123, pid c402.*is_hidraw 1',line,re.I) for line in lines):
        raise RuntimeError('Missing exact fixture hidraw route trace')
    if not any('trace:hid:bus_create_hid_device' in line and
               re.search(r'desc \{vid f123, pid c402.*is_hidraw 1',line,re.I) for line in lines):
        raise RuntimeError('Missing accepted WineBus HID PDO for fixture')
