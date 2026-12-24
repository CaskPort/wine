#!/usr/bin/env python3
"""Offline, report-only comparison of explicitly flushed synthetic Wine prefix evidence.
"""
import argparse,io,hashlib,importlib.util,json,os,posixpath,re,shutil,stat,subprocess,sys,tarfile,tempfile,zipfile
from pathlib import Path

def require(ok,msg):
    if not ok:raise ValueError(msg)
def sha(path):
    with path.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def decode(blob):
    if blob.startswith(b"\xff\xfe"):return blob.decode("utf-16")
    return blob.decode("utf-8")
def registry(blob,kind):
    lines=decode(blob).splitlines()
    require(lines and lines[0]==("WINE REGISTRY Version 2" if kind=="hive" else "Windows Registry Editor Version 5.00"),"registry header")
    values={};volatile={}; key=None;meta=[];i=1
    while i<len(lines):
        line=lines[i];i+=1
        if not line:continue
        # Only Wine's own serialized key timestamps are excluded from the
        # normalized view. Keep both raw hashes and the excluded records.
        if kind=="hive" and (m:=re.fullmatch(r"\[(.*)\] ([0-9]+)",line)):
            key=m[1]; require(key not in values,"duplicate registry key")
            values[key]={};volatile[key]={"key_timestamp":m[2]}
        elif kind=="export" and (m:=re.fullmatch(r"\[(.*)\]",line)):
            key=m[1];require(key not in values,"duplicate export key");values[key]={}
        elif kind=="hive" and (m:=re.fullmatch(r"#time=([0-9a-fA-F]+)",line)):
            require(key is not None and "filetime" not in volatile[key],"invalid registry key time")
            volatile[key]["filetime"]=m[1]
        elif key is not None and (m:=re.fullmatch(r'("(?:[^"\\]|\\.)*"|@)=(.*)',line)):
            name,encoded=m.groups()
            require(name not in values[key],"duplicate registry value")
            while encoded.endswith("\\") and re.match(r"hex(?:\([0-9a-fA-F]+\))?:",encoded):
                require(i<len(lines) and re.match(r"^\s+[0-9a-fA-F]",lines[i]),"bad hex continuation")
                encoded=encoded[:-1]+lines[i].lstrip();i+=1
            values[key][name]=encoded
        elif line.startswith(("#class=","#link")) and key is not None:
            require(line not in values[key],"duplicate registry metadata");values[key][line]=None
        elif line.startswith((";;",";","#arch=")):
            meta.append(line)
        else:raise ValueError("unrecognized registry record: "+line[:160])
    require(bool(values),"empty registry")
    if kind=="hive":
        require(all("filetime" in v for v in volatile.values()),"missing timestamp record")
        require(meta.count("#arch=win64")==1,"unexpected prefix architecture")
    return {"values":values,"metadata":meta,"volatile":volatile,"raw_sha256":hashlib.sha256(blob).hexdigest()}

def changes(a,b):
    return {k:[a.get(k),b.get(k)] for k in sorted(a.keys()|b.keys()) if k not in a or k not in b or a[k]!=b[k]}
def compare(old,new):
    out={}
    for k in sorted(old["registry"].keys()|new["registry"].keys()):
        a,b=old["registry"][k],new["registry"][k]
        result={}
        for key in sorted(a["values"].keys()|b["values"].keys()):
            if key not in a["values"] or key not in b["values"]:result[key]={"key":[a["values"].get(key),b["values"].get(key)]}
            elif v:=changes(a["values"][key],b["values"][key]):result[key]={"values":v}
        out[k]={"raw_sha256":[a["raw_sha256"],b["raw_sha256"]],"metadata_diff":changes(dict(enumerate(a["metadata"])),dict(enumerate(b["metadata"]))),"key_or_value_diff":result,"timestamp_changes":len(changes(a["volatile"],b["volatile"]))}
    ai,bi=old["inventory"],new["inventory"]
    raw=changes(ai,bi)
    # mtime is reported separately; contents (including all three raw hives),
    # sizes, mode and link targets are never ignored from this file diff.
    av,bv=({k:{x:y for x,y in v.items() if x!="mtime_ns"} for k,v in e.items()} for e in (ai,bi))
    return {"registry":out,"files":changes(av,bv),"raw_inventory_changes":len(raw),"mtime_only_changes":len(raw.keys()-changes(av,bv).keys()),
            "classification":"REPORT_ONLY; no unexplained delta accepted as equivalent"}


HIVES=("system.reg","user.reg","userdef.reg")
EXPORTS=("HKLM","HKCU","HKU-default")
LANES=("old","new","old-flush-control","new-flush-control")
CASE_FILES={"version.log","boot.log","probe-32.log","probe-64.log","HKLM.log","HKCU.log","HKU-default.log",
            "HKLM.reg","HKCU.reg","HKU-default.reg",*HIVES,"shutdown.log","server-wait.log","server-kill.log",
            "server-final-wait.log","top-before-shutdown.json","top-after-shutdown.json",
            "top-after-explicit-flush.json","flush.log","snapshot.json","status.json","quiesced.json"}
ROOT_FILES={"selftest.log","pe.txt","probe-hashes.txt","run.log",
            "results/status.json","results/comparison.json"}
ALLOWED=ROOT_FILES|{f"results/{lane}/{name}" for lane in LANES for name in CASE_FILES}

def unique_json(pairs):
    out={}
    for k,v in pairs:
        require(k not in out,"duplicate JSON key");out[k]=v
    return out

def read_json(z,name):
    return json.loads(z.read(name),object_pairs_hook=unique_json)

def checked_members(z,allowed,limit):
    total=0;seen=set()
    for x in z.infolist():
        require(x.filename in allowed and x.filename not in seen and not x.is_dir()
                and not x.flag_bits&1 and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG)
                and 0<=x.file_size<=64*1024**2,"unsafe evidence member "+x.filename)
        seen.add(x.filename);total+=x.file_size
        require(total<=limit,"evidence total bound")
    return seen

def validate_inventory(inv):
    require(isinstance(inv,dict) and 0<len(inv)<=100000,"inventory size")
    for n,row in inv.items():
        require(isinstance(n,str) and all(p not in ("",".","..") for p in n.split("/"))
                and "\\" not in n and all(ord(c)>=32 for c in n),"inventory path")
        require(isinstance(row,dict) and row.get("type") in ("file","directory","symlink")
                and type(row.get("mode")) is int and 0<=row["mode"]<=0o7777
                and type(row.get("mtime_ns")) is int,"inventory entry")
        if row["type"]=="file":
            require(set(row)=={"type","mode","mtime_ns","size","sha256"} and type(row["size"]) is int
                    and row["size"]>=0 and isinstance(row["sha256"],str)
                    and re.fullmatch("[0-9a-f]{64}",row["sha256"]),"inventory file")
        elif row["type"]=="symlink":
            require(set(row)=={"type","mode","mtime_ns","target"} and isinstance(row["target"],str),"inventory link")
        else:require(set(row)=={"type","mode","mtime_ns"},"inventory directory")
    for n in inv:
        parent=posixpath.dirname(n)
        if parent:require(parent in inv and inv[parent]["type"]=="directory","inventory parent")
    for n in ("drive_c/windows/system32","drive_c/windows/syswow64"):
        require(n in inv and inv[n]["type"]=="directory","missing architecture dirs")

def verify_snapshot(z,lane):
    p=f"results/{lane}/";status=read_json(z,p+"status.json")
    require(status=={"lane":lane,"flush_control":True,"success":True,"error":None},"explicit-flush lane status")
    require(read_json(z,p+"quiesced.json")=={"normal_wait":True},"normal shutdown wait")
    require(z.read(p+"flush.log").splitlines()==[b"PREFIX_FLUSH HKLM=0 HKCU=0 HKU_DEFAULT=0 OPEN=0"],"explicit flush success")
    for n in ("top-after-explicit-flush.json","top-after-shutdown.json"):
        top=read_json(z,p+n)
        require(top["hives"]==dict.fromkeys(HIVES,"file"),"missing explicit-flush hive")
        for hive in HIVES:
            require(sum(x["name"]==hive and x["type"]=="file" for x in top["entries"])==1,"top-level hive witness")
    for bits in (32,64):
        require(z.read(p+f"probe-{bits}.log").splitlines().count(f"wow64-probe-ok:{bits}".encode())==1,"boot marker")
    data=read_json(z,p+"snapshot.json")
    require(set(data)=={"registry","inventory"} and set(data["registry"])==set(HIVES+EXPORTS),"snapshot schema")
    validate_inventory(data["inventory"])
    for n in HIVES:
        raw=z.read(p+n);h=data["inventory"][n]
        require(h["type"]=="file" and h["size"]==len(raw) and h["sha256"]==hashlib.sha256(raw).hexdigest(),"raw hive inventory hash")
        require(registry(raw,"hive")==data["registry"][n],"raw hive parser mismatch")
    for n in EXPORTS:
        require(registry(z.read(p+n+".reg"),"export")==data["registry"][n],"explicit export parser mismatch")
    return data

def consume(path,expected_sha,expected_size,source_ids,historical=False):
    require(isinstance(expected_sha,str) and re.fullmatch("[0-9a-f]{64}",expected_sha)
            and type(expected_size) is int and 0<expected_size<=100*1024**2,"outer pin")
    require(path.stat().st_size==expected_size and sha(path)==expected_sha,"outer evidence seal")
    with zipfile.ZipFile(path) as outer:
        require(checked_members(outer,{"prefix-evidence.zip"},100*1024**2)=={"prefix-evidence.zip"},"outer members")
        inner=outer.read("prefix-evidence.zip")
    require(len(source_ids)==2 and len(set(source_ids))==2 and all(type(n) is int and 0<n<2**63 for n in source_ids),"source artifact ids")
    metadata_names=[f"{n}.json" for n in source_ids]
    with zipfile.ZipFile(io.BytesIO(inner)) as z:
        checked_members(z,ALLOWED|set(metadata_names),256*1024**2)
        statuses=read_json(z,"results/status.json")
        lanes=("old-flush-control","new-flush-control") if historical else ("old","new")
        require(all(n in statuses and statuses[n] is None for n in lanes),"comparison lane failed")
        if historical:
            require(all(isinstance(statuses.get(n),str) and statuses[n].startswith("hive missing") for n in ("old","new")),
                    "historical unflushed failure missing")
        a,b=(verify_snapshot(z,n) for n in lanes)
        require(z.read(f"results/{lanes[0]}/version.log")==z.read(f"results/{lanes[1]}/version.log"),"Wine version mismatch")
        provenance={}
        for aid,name in zip(source_ids,metadata_names):
            zmeta=read_json(z,name);w=zmeta["workflow_run"]
            require(zmeta["id"]==aid and isinstance(zmeta["digest"],str) and re.fullmatch(r"sha256:[0-9a-f]{64}",zmeta["digest"])
                    and type(zmeta["size_in_bytes"]) is int and 0<zmeta["size_in_bytes"]<=600_100_000
                    and w["repository_id"]==1389904798 and w["head_repository_id"]==1389904798
                    and type(w["id"]) is int and w["id"]>0 and isinstance(w["head_sha"],str)
                    and re.fullmatch("[0-9a-f]{40}",w["head_sha"])
                    and re.fullmatch(r"wow64-candidate-[0-9a-f]{40}-[1-9][0-9]*",zmeta["name"]),"source artifact provenance")
            provenance[name]=zmeta
        report=compare(a,b)
        return dict(schema=1,advisory=True,outer_sha256=expected_sha,outer_bytes=expected_size,
                    inner_sha256=hashlib.sha256(inner).hexdigest(),lanes=lanes,statuses=statuses,
                    source_artifact_metadata=provenance,comparison=report)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--artifact",required=True,type=Path)
    p.add_argument("--sha256",required=True)
    p.add_argument("--bytes",required=True,type=int)
    p.add_argument("--source-artifacts",nargs=2,type=int,required=True,metavar=("BASELINE_ID","CANDIDATE_ID"))
    p.add_argument("--historical-flush-controls",action="store_true",help="explicit opt-in to compare historical successful controls while retaining red primary lanes")
    p.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    try:
        report=consume(a.artifact,a.sha256,a.bytes,a.source_artifacts,a.historical_flush_controls)
        code=0
    except (ValueError,KeyError,TypeError,OSError,UnicodeError,zipfile.BadZipFile) as e:
        report={"schema":1,"advisory":True,"error":str(e)};code=2
    a.output.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    if code: print("Prefix audit incomplete:",report["error"],file=sys.stderr)
    else: print("Prefix audit complete (report-only):",report["statuses"])
    return code
if __name__=="__main__":sys.exit(main())
