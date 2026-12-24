#!/usr/bin/env python3
"""Report-only fresh Wine prefix comparison of exact #68 overlay archives.
Never read an existing prefix, never follow prefix symlinks, never normalize
registry values. Requires the already reviewed compare-install.py beside this file.
"""
import hashlib,importlib.util,json,os,posixpath,re,shutil,stat,subprocess,sys,tarfile,tempfile,zipfile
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

def inventory(root):
    result={}
    def walk(p):
        for item in sorted(p.iterdir()):
            n=item.relative_to(root).as_posix(); st=item.lstat()
            r={"mode":stat.S_IMODE(st.st_mode), "mtime_ns":st.st_mtime_ns}
            if stat.S_ISLNK(st.st_mode):r.update(type="symlink",target=os.readlink(item))
            elif stat.S_ISDIR(st.st_mode):r.update(type="directory");walk(item)
            elif stat.S_ISREG(st.st_mode):r.update(type="file",size=st.st_size,sha256=sha(item))
            else:raise ValueError("unexpected prefix file type "+n)
            result[n]=r
    walk(root);return result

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

def extract_verified(path,pin,target,work):
    spec=importlib.util.spec_from_file_location("compare_install",Path(__file__).with_name("compare-install.py"))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    m.scan(path,pin)  # exact archive pins, tar path/link inventory, original SHA
    inner=work/"archive.tar.zst"
    with zipfile.ZipFile(path) as z, z.open("wine-wow64.tar.zst") as src,inner.open("xb") as dst:shutil.copyfileobj(src,dst)
    require(sha(inner)==pin[4],"archive changed after scan")
    tar=work/"archive.tar"
    subprocess.run(["zstd","-dq","-o",str(tar),str(inner)],check=True,timeout=90)
    require(tar.stat().st_size<4*1024**3,"expanded archive bound")
    target.mkdir()
    with tarfile.open(tar) as t:t.extractall(target,filter="data")
    tar.unlink();inner.unlink()

def invoke(argv,env,log,timeout=120):
    with log.open("wb") as f:
        r=subprocess.run(list(map(str,argv)),env=env,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
    require(r.returncode==0,"command failed: "+str(argv[0])+" "+str(r.returncode))
    return r

def snapshot(zip_path,pin,case,out,probes):
    out.mkdir()
    install=case/"install";prefix=case/"prefix";home=case/"home"
    require(not any(x.exists() for x in (install,prefix,home)),"not fresh")
    home.mkdir();(home/"config").mkdir();(home/"data").mkdir();(home/"cache").mkdir()
    extract_verified(zip_path,pin,install,case)
    wine=install/"bin/wine";server=install/"bin/wineserver"
    require(wine.is_file() and server.is_file(),"missing loader")
    env={"PATH":"/usr/bin:/bin","HOME":str(home),"XDG_CONFIG_HOME":str(home/"config"),"XDG_DATA_HOME":str(home/"data"),
      "XDG_CACHE_HOME":str(home/"cache"),"DISPLAY":os.environ["DISPLAY"],"XAUTHORITY":os.environ["XAUTHORITY"],
      "WINEPREFIX":str(prefix),"WINEARCH":"win64","WINELOADER":str(wine),"WINESERVER":str(server),
      "WINEDLLOVERRIDES":"winemenubuilder.exe,mscoree,mshtml=d","WINEDEBUG":"-all","LC_ALL":"C","TZ":"UTC"}
    # Same path, architecture, executable bytes, HOME, display, UID and
    # environment in both cases. Never access the caller's existing prefix.
    ok=False
    try:
        invoke([wine,"--version"],env,out/"version.log",15)
        require(not prefix.exists(),"version command created prefix")
        invoke([wine,"wineboot.exe","--init"],env,out/"boot.log",180)
        for bits in (32,64):
            invoke([wine,probes/f"probe-{bits}.exe"],env,out/f"probe-{bits}.log")
            require((out/f"probe-{bits}.log").read_text().splitlines().count(f"wow64-probe-ok:{bits}")==1,"probe marker")
        for name,key in (("HKLM",r"HKEY_LOCAL_MACHINE"),("HKCU",r"HKEY_CURRENT_USER"),("HKU-default",r"HKEY_USERS\.Default")):
            dest=out/(name+".reg")
            invoke([wine,"reg.exe","export",key,"Z:"+str(dest).replace("/","\\"),"/y"],env,out/(name+".log"))
            require(dest.is_file() and not dest.is_symlink(),"registry export missing "+name)
        invoke([wine,"wineboot.exe","--end-session","--kill","--shutdown","--force"],env,out/"shutdown.log")
        # Wait for genuine server termination and registry flush. A forced
        # server kill is only failure cleanup, never a successful snapshot.
        invoke([server,"-w"],env,out/"server-wait.log",45)
        ok=True
    finally:
        if not ok:
            # Both fallbacks are bounded to this case-owned prefix. Never
            # allow failed quiescence to produce a comparison.
            try:
                with (out/"server-kill.log").open("wb") as f:subprocess.run([server,"-k"],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=15)
            finally:invoke([server,"-w"],env,out/"server-final-wait.log",30)
    require(ok,"prefix not quiescent")
    reg={}
    for name in ("system.reg","user.reg","userdef.reg"):
        src=prefix/name
        require(src.is_file() and not src.is_symlink(),"hive missing "+name)
        shutil.copyfile(src,out/name)
        reg[name]=registry(src.read_bytes(),"hive")
    for name in ("HKLM","HKCU","HKU-default"):reg[name]=registry((out/(name+".reg")).read_bytes(),"export")
    inv=inventory(prefix)
    require("drive_c/windows/system32" in inv and "drive_c/windows/syswow64" in inv,"missing expected architecture dirs")
    record={"registry":reg,"inventory":inv}
    (out/"snapshot.json").write_text(json.dumps(record,ensure_ascii=False,sort_keys=True)+"\n")
    # Delete only exact owned case children after successful server exit.
    for x in (install,prefix,home):
        require(x.parent==case and x.is_dir() and not x.is_symlink(),"unsafe cleanup")
        shutil.rmtree(x)
    return record

def main():
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_ACTIONS")=="true","hosted only")
    require(set(Path("/proc/net/dev").read_text().splitlines()[i].split(":")[0].strip() for i in range(2,len(Path("/proc/net/dev").read_text().splitlines())))=={"lo"},"isolated network namespace required")
    old,new,out,probes=map(Path,sys.argv[1:])
    out.mkdir()
    spec=importlib.util.spec_from_file_location("compare_install",Path(__file__).with_name("compare-install.py"))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    case=Path(tempfile.mkdtemp(dir=out.parent,prefix="prefix29-"))
    a=snapshot(old,m.PINS[0],case,out/"old",probes)
    b=snapshot(new,m.PINS[1],case,out/"new",probes)
    require((out/"old/version.log").read_text()==(out/"new/version.log").read_text(),"Wine version mismatch")
    results=compare(a,b)
    (out/"comparison.json").write_text(json.dumps(results,ensure_ascii=False,sort_keys=True)+"\n")
    print(json.dumps({"registry_changes":{k:len(v["key_or_value_diff"]) for k,v in results["registry"].items()},"file_changes":len(results["files"]),"classification":results["classification"]}))
    case.rmdir()
if __name__=="__main__":main()
