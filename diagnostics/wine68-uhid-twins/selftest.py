"""Independent descriptor parser: no UHID device or fake hardware."""
import re
from pathlib import Path
h=Path(__file__).with_name('fixture.h').read_text()
def array(name):
    body=re.search(rf'{name}\[.*?\]\s*=\s*\{{(.*?)\}};',h,re.S).group(1)
    body=re.sub(r'/\*.*?\*/','',body,flags=re.S)
    return bytes(int(x,0) for x in re.findall(r'0x[0-9a-f]+|\b\d+\b',body))
data=array('descriptor')
assert len(data)==38
size=count=report_id=0
page=usage=None
bits={}
depth=0
i=0
while i<len(data):
    head=data[i]; i+=1
    length=(0,1,2,4)[head&3]
    value=int.from_bytes(data[i:i+length],'little'); i+=length
    typ=(head>>2)&3
    tag=head>>4
    if typ==1:
        if tag==0: page=value
        elif tag==7: size=value
        elif tag==8: report_id=value
        elif tag==9: count=value
    elif typ==2 and tag==0: usage=value
    elif typ==0:
        if tag==10:
            assert depth==0 and value==1 and page==0xff00 and usage==1
            depth+=1
        elif tag==12:
            depth-=1
        elif tag in (8,9):
            assert depth==1 and value==2 and report_id
            bits[(tag,report_id)]=bits.get((tag,report_id),0)+size*count
assert depth==0 and bits=={(8,1):16,(9,2):16}
from peers import EXPECTED
all_pairs=[pair for pairs in EXPECTED.values() for pair in pairs]
assert len(all_pairs)==5
assert len({out for out,_ in all_pairs})==5 and len({inp for _,inp in all_pairs})==5
assert all(len(bytes.fromhex(out))==3 and len(bytes.fromhex(inp))==3 and out.startswith('02') and inp.startswith('01') for out,inp in all_pairs)
print('UHID_TWIN_DESCRIPTOR_SELFTEST_PASS')
