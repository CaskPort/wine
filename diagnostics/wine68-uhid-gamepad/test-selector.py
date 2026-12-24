"""Pure selector/order and real-log rejection controls, no runtime/device access."""
import sys
from pathlib import Path
from selector import ADD,QUERY,FULL_KEY,prepare,validate_query,validate_route

good=f'{FULL_KEY}\r\n    Hidraw    REG_DWORD    0x1\r\n'
calls=[]
def run_wine(argv):
    calls.append(tuple(argv))
    return good if argv==QUERY else 'success'
def run_server(flag): calls.append(flag)
def quiescence(): calls.append('exact-prefix-quiescent')
prepare(run_wine,run_server,quiescence)
assert calls==[tuple(ADD),tuple(QUERY),'-k','-w','exact-prefix-quiescent']
passed=1
def reject(fn,*args):
    global passed
    try:fn(*args)
    except RuntimeError:passed+=1
    else:raise AssertionError(f'Unexpected acceptance: {args}')
for wrong in (good.replace('F123/C402','F123/C401'),
              good.replace('REG_DWORD','REG_SZ'),
              good.replace('0x1','0x0'),
              good+good,
              '    Hidraw    REG_DWORD    0x1'):
    reject(validate_query,wrong)
calls.clear()
def bad_query(argv):
    calls.append(tuple(argv))
    return good.replace('0x1','0x0') if argv==QUERY else 'success'
reject(prepare,bad_query,run_server,quiescence)
assert calls==[tuple(ADD),tuple(QUERY)]
calls.clear()
def bad_shutdown(flag):
    calls.append(flag)
    raise RuntimeError('shutdown failed')
reject(prepare,run_wine,bad_shutdown,quiescence)
assert calls==[tuple(ADD),tuple(QUERY),'-k']
accepted='''0130:trace:hid:load_device_options - f123/c402: enabling hidraw
0130:trace:hid:hidraw_device_create dev 0x7af1c0009010, node "/dev/hidraw0", desc {vid f123, pid c402, version 0000, interface 0, index 00000000, is_gamepad 0, is_hidraw 1, bus_type 1, bus_id ffffffff}.
0130:trace:hid:bus_create_hid_device desc {vid f123, pid c402, version 0000, interface 0, index 00000000, is_gamepad 0, is_hidraw 1, bus_type 1, bus_id ffffffff}, parent L"hidraw", unix_device 0x7af1c0009010
'''
validate_route(accepted,Path('/dev/hidraw0'));passed+=1
for mutant in (accepted.replace('enabling hidraw','disabling hidraw'),
               accepted.replace('/dev/hidraw0','/dev/hidraw1'),
               accepted.replace('bus_create_hid_device','other_function'),
               accepted.replace('is_hidraw 1','is_hidraw 0'),
               accepted+'0130:warn:hid:bus_main_thread ignoring hidraw device f123:c402 with usages 0001:0005\n'):
    reject(validate_route,mutant,Path('/dev/hidraw0'))
# Actual archived old trace optionally supplied in local review. It must fail
# despite a correct descriptor and successful hidraw enumeration.
if len(sys.argv)>1:
    for path in sys.argv[1:]:
        actual=Path(path).read_text()
        assert 'ignoring hidraw device f123:c402' in actual
        assert 'udev "/dev/hidraw0"' in actual
        reject(validate_route,actual,Path('/dev/hidraw0'))
print('GAMEPAD_SELECTOR_ORDER_AND_ROUTE_SELFTEST_PASS',passed)
