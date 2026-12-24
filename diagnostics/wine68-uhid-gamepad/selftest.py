"""Independent descriptor/transition parser; no device or fabricated runtime."""
import re
from pathlib import Path
from peers import REPORTS,STATES
h=Path(__file__).with_name('fixture.h').read_text()
body=re.search(r'descriptor\[\]\s*=\s*\{(.*?)\};',h,re.S).group(1)
body=re.sub(r'/\*.*?\*/','',body,flags=re.S)
data=bytes(int(x,0) for x in re.findall(r'0x[0-9a-f]+|\b\d+\b',body))
assert len(data)==45
size=count=report_id=0
page=usage=None
depth=0
fields=[]
usages=[]
minimum=maximum=None
i=0
while i<len(data):
    head=data[i];i+=1
    length=(0,1,2,4)[head&3]
    value=int.from_bytes(data[i:i+length],'little')
    signed=int.from_bytes(data[i:i+length],'little',signed=True)
    i+=length
    typ=(head>>2)&3;tag=head>>4
    if typ==1:
        if tag==0:page=value
        elif tag==1:minimum=signed
        elif tag==2:maximum=signed if minimum<0 else value
        elif tag==7:size=value
        elif tag==8:report_id=value
        elif tag==9:count=value
    elif typ==2:
        if tag==0:usage=value;usages.append(value)
        elif tag in (1,2):usages.append(value)
    elif typ==0:
        if tag==10:
            assert depth==0 and value==1 and page==1 and usage==5
            depth+=1
        elif tag==12:depth-=1
        elif tag==8:
            assert report_id==1 and depth==1
            fields.append((page,tuple(usages),minimum,maximum,size,count,value))
        usages=[]
assert depth==0
assert fields==[(1,(0x30,0x31),-127,127,8,2,2),(9,(1,4),0,1,1,4,2),(9,(),0,1,4,1,3)],fields
assert all(len(r)==4 and r[0]==1 for r in REPORTS)
assert [(int.from_bytes(r[1:2],'little',signed=True),int.from_bytes(r[2:3],'little',signed=True),r[3]) for r in REPORTS]==list(STATES)
print('UHID_GAMEPAD_DESCRIPTOR_SELFTEST_PASS')
