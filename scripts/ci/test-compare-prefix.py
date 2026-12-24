#!/usr/bin/env python3
import runpy
from pathlib import Path
globals().update(runpy.run_path(str(Path(__file__).with_name("compare-prefix.py"))))

import copy
base=b'WINE REGISTRY Version 2\n;; Relative keys\n#arch=win64\n[Software\\\\Test] 1\n#time=12345678\n"abc"=dword:00000001\n"quoted\\\"name"=hex(7):01,\\\n  02\n[Empty] 2\n#time=12345679\n'
a=registry(base,"hive");b=registry(base.replace(b"] 1",b"] 9").replace(b"12345678",b"99999999"),"hive")
x={"registry":{"system.reg":a},"inventory":{"a":{"type":"file","size":1,"sha256":"a","mode":420,"mtime_ns":0},"b":{"type":"symlink","target":"x","mode":511,"mtime_ns":1}}};y=copy.deepcopy(x);y["registry"]["system.reg"]=b
r=compare(x,y);assert r["registry"]["system.reg"]["key_or_value_diff"]=={} and r["registry"]["system.reg"]["timestamp_changes"]==1
for old,new in ((b'"abc"=dword:00000001\n',b""),(b"dword:00000001",b"hex:01,00,00,00"),(b"00000001",b"00000002"),(b'hex(7):01',b'hex(2):01')):
 z=copy.deepcopy(x);z["registry"]["system.reg"]=registry(base.replace(old,new),"hive")
 assert compare(x,z)["registry"]["system.reg"]["key_or_value_diff"]
for mutation in ("delete","link","type","data","mtime"):
 z=copy.deepcopy(x)
 if mutation=="delete":del z["inventory"]["a"]
 elif mutation=="link":z["inventory"]["b"]["target"]="y"
 elif mutation=="type":z["inventory"]["b"]={"type":"file","mode":511,"mtime_ns":1,"sha256":"x","size":1}
 elif mutation=="data":z["inventory"]["a"]["sha256"]="b"
 else:z["inventory"]["a"]["mtime_ns"]=2
 assert bool(compare(x,z)["files"])==(mutation!="mtime")
 assert compare(x,z)["raw_inventory_changes"]==1
for bad in (base.replace(b"#time=12345678\n",b""),base.replace(b"#arch=win64",b"#arch=win32"),base.replace(b'"abc"=dword:00000001',b'"abc"=dword:00000001\n"abc"=dword:00000001')):
 try:registry(bad,"hive")
 except ValueError:pass
 else:raise AssertionError("bad hive accepted")
export='Windows Registry Editor Version 5.00\r\n\r\n[HKEY_CURRENT_USER\\Software]\r\n@="x"\r\n'.encode("utf-16")
assert registry(export,"export")["values"]=={"HKEY_CURRENT_USER\\Software":{"@":'"x"'}}
print("14 registry/prefix controls pass")
