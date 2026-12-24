from oracle import control, observed
def phase(n,v,t="00ef"):return f"PHASE {n} tid={t} value={v:08x}\n"
common = ''.join(phase(n,v) for n,v in (("bits",32),("posted_begin",0),("posted_return",1),("posted_exact",0x8049)))
fault=common+phase("fault_begin",1)+phase("fault_return",0xc0000005)
line="00ef:warn:seh:dispatch_exception backtrace: --- Exception 0xc0000005 at wow64win+0x1234.\n"
debug="CONTROL_BEGIN 00ef\n"+line+"CONTROL_END 00ef\n"
assert control(fault,debug,0,32,"fault")
for bad in ("",debug.replace("00ef","00ff"),debug+debug):
    assert not control(fault,bad,0,32,"fault")
assert not control(fault.replace("c0000005","00000001"),debug,0,32,"fault")
assert not control(fault,debug,5,32,"fault")
wait=common+phase("wait_begin",0)+phase("wait_return",1)+phase("timer_exact",0x113)
assert control(wait,"",0,32,"wait")
assert not control(wait.replace("00000113","00000112"),"",0,32,"wait")
base="entry 0 0 239 0 0 32 0\nready 0 0 0 0 0 32 0\n"
broken=base+"first_result 0 0 3221225477 0 0 2 0\n"
observed_debug="M12_FIRST 00ef\n"+line+"M12_END 00ef\n"
assert observed(broken,observed_debug,5,True)["state"]=="FAULT_REPRODUCED"
assert observed(broken,"",5,True)["state"]=="FAULT_UNLOCALIZED"
assert observed(broken,debug,5,False)["state"]=="NO_STARTUP_WITNESS"
alive=base+"first_result 0 0 1 0 0 0 0\n"+("tick 0 0 0 0 0 0 0\n"*3)+"bounded_exit 0 0 0 0 0 0 0\n"
assert observed(alive,"",0,True)["state"]=="PUMP_ALIVE"
assert observed(alive,"",1,True)["state"]=="OTHER_PUMP_RESULT"
assert observed(broken,debug,5,True)["state"]=="FAULT_UNLOCALIZED"
print("14 oracle controls passed")
