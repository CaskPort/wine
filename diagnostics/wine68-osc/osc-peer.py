#!/usr/bin/env python3
"""Native independent loopback peer, exact OSC vectors, positive and wrong-reply control."""
import json, re, socket, struct, subprocess, sys
from pathlib import Path

def string(s):
    raw=s.encode('ascii')+b'\0'
    return raw+b'\0'*((-len(raw))%4)
REQUEST=string('/cask/probe')+string(',ifs')+struct.pack('!if',-16909060,-.625)+string('req-7')
REPLY=string('/cask/ack')+string(',ifs')+struct.pack('!if',287454020,.15625)+string('ack-7')
assert REQUEST.hex()=='2f6361736b2f70726f6265002c69667300000000fefdfcfcbf2000007265712d37000000'
assert REPLY.hex()=='2f6361736b2f61636b0000002c69667300000000112233443e20000061636b2d37000000'

def trial(command,bits,negative):
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as sock:
        sock.bind(('127.0.0.1',0)); sock.settimeout(15)
        port=sock.getsockname()[1]
        p=subprocess.Popen([*command,str(port)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            payload,source=sock.recvfrom(128)
            assert source[0]=='127.0.0.1' and source[1]!=port and payload==REQUEST
            assert struct.unpack('!if',payload[20:28])==(-16909060,-.625)
            sock.sendto((b'X'+REPLY[1:]) if negative else REPLY,source)
            stdout,stderr=p.communicate(timeout=10)
            ready=f'OSC_READY bits={bits} local={source[1]} peer={port}'
            assert stdout.splitlines().count(ready)==1,(stdout,stderr[-300:])
            if negative:
                assert p.returncode==4 and stdout.splitlines().count('OSC_ACK_MISMATCH')==1 and 'OSC_ACK_PASS' not in stdout
            else:
                assert p.returncode==0 and stdout.splitlines().count(f'OSC_ACK_PASS bits={bits} int=287454020 float=0.15625')==1,(stdout,stderr[-300:])
            return dict(bits=bits,negative=negative,peer_port=port,source_port=source[1],request=payload.hex(),result='PASS',rc=p.returncode,stdout=stdout)
        finally:
            if p.poll() is None:p.kill();p.communicate()

if __name__=='__main__':
    bits=int(sys.argv[1]);command=sys.argv[2:]
    assert bits in (32,64) and command
    rows=[trial(command,bits,flag) for flag in (False,True)]
    print(json.dumps(rows,indent=2))
