import importlib.util
from pathlib import Path
spec = importlib.util.spec_from_file_location("compare_install", Path(__file__).with_name("compare-install.py"))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
from sys import argv
import sys, json, struct, os
scan, compare, PINS, canon, pe = m.scan, m.compare, m.PINS, m.canon, m.pe

a=scan(Path(sys.argv[1]),PINS[0]);b=scan(Path(sys.argv[2]),PINS[1]);r=compare(a,b)
print(json.dumps({"entries":[len(a[0]),len(b[0])],"types":[{k:sum(x["type"]==k for x in e[0].values()) for k in ("dir","file","symlink","hardlink")} for e in (a,b)],"dlls":[len(a[1]),len(b[1])],"exports":[sum(map(len,a[1].values())),sum(map(len,b[1].values()))],"counts":{k:len(v) for k,v in r.items()}}))
if os.environ.get("MANIFEST_OUTPUT"):
    Path(os.environ["MANIFEST_OUTPUT"]).write_text(json.dumps({"entries":[len(a[0]),len(b[0])],"dlls":[len(a[1]),len(b[1])],"exports":[sum(map(len,a[1].values())),sum(map(len,b[1].values()))],"counts":{k:len(v) for k,v in r.items()},"diff":r},indent=2)+"\n")
import copy
c=copy.deepcopy(b);n=next(iter(c[1])); del c[0][n];del c[1][n];assert n in compare(b,c)["removed"]
c=copy.deepcopy(b);ln=next(n for n,x in c[0].items() if x["type"]=="symlink");c[0][ln]["target"]="wrong";assert ln in compare(b,c)["type_mode_or_target"]
c=copy.deepcopy(b);n=next(n for n,x in c[1].items() if x);ord=next(iter(c[1][n]));del c[1][n][ord];assert [n,ord,b[1][n][ord],None] in compare(b,c)["export_diff"]
for n in ("../bad","/bad","x//y","x/../y","x/./y"):
    try:canon(n)
    except ValueError:pass
    else:raise AssertionError(n)
for data in (b"",b"MZ",b"not a PE"):
    try:pe(data)
    except (ValueError,struct.error):pass
    else:raise AssertionError("bad PE")
try:scan(Path(sys.argv[1]),PINS[1])
except ValueError:pass
else:raise AssertionError("wrong pins")
print("12 negative mutation/seal controls PASS")
