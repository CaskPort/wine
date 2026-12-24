from native_protocol import pairs,Button,Cookie,Event,Raw
import ctypes as C
rows=[('down',1,3,100),('up',1,3,200)]
pairs(rows,1)
for bad in ([],rows[:1],rows*2,rows[::-1]):
    try:pairs(bad,1)
    except AssertionError:pass
    else:raise RuntimeError('false pass')
assert C.sizeof(Event)==24*C.sizeof(C.c_long)
assert Cookie.data.offset>Cookie.cookie.offset
assert Raw.detail.offset>Raw.sourceid.offset
assert Button.button.offset>Button.state.offset
print('PROTOCOL_CONTROL_PASS 1+4 (synthetic only)')
