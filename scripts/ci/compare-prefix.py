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

# Never write case-owned install/prefix/HOME or registry export destinations under
# the upload root. Only these exact bounded regular files may cross that boundary.
CASE_FILES={"version.log","boot.log","probe-32.log","probe-64.log","HKLM.log","HKCU.log","HKU-default.log",
            "HKLM.reg","HKCU.reg","HKU-default.reg","system.reg","user.reg","userdef.reg",
            "shutdown.log","server-wait.log","server-kill.log","server-final-wait.log",
            "top-before-shutdown.json","top-after-shutdown.json","top-after-explicit-flush.json",
            "flush.log","snapshot.json","status.json","quiesced.json"}
ROOT_FILES={"17658396706.json","17783462206.json","selftest.log","pe.txt","probe-hashes.txt","run.log",
            "results/status.json","results/comparison.json"}
LANES=("old","new","old-flush-control","new-flush-control")
ALLOWED=ROOT_FILES|{f"results/{lane}/{name}" for lane in LANES for name in CASE_FILES}
HIVES=("system.reg","user.reg","userdef.reg")

def write_top(prefix,dest):
    require(prefix.is_dir() and not prefix.is_symlink(),"prefix root missing or unsafe")
    rows=[]
    for p in sorted(prefix.iterdir()):
        st=p.lstat()
        mode=st.st_mode
        kind="directory" if stat.S_ISDIR(mode) else "file" if stat.S_ISREG(mode) else "symlink" if stat.S_ISLNK(mode) else "other"
        rows.append(dict(name=p.name,type=kind,mode=stat.S_IMODE(mode),size=st.st_size))
    require(len(rows)<=1024,"unexpected prefix top-level entries")
    dest.write_text(json.dumps(dict(entries=rows,hives={n:next((r["type"] for r in rows if r["name"]==n),"missing") for n in HIVES}),indent=2)+"\n")

def safe_read(root,name):
    require(root.is_dir() and not root.is_symlink(),"unsafe evidence root")
    p=root/Path(name)
    require(all(not (root/Path(*Path(name).parts[:i])).is_symlink() for i in range(1,len(Path(name).parts)+1)),
            "unsafe evidence symlink "+name)
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as f:
        st=os.fstat(f.fileno())
        require(stat.S_ISREG(st.st_mode) and st.st_nlink==1 and st.st_size<=64*1024**2,
                "unsafe evidence type/size "+name)
        data=f.read(64*1024**2+1)
        require(len(data)==st.st_size,"evidence changed "+name)
        return data

def publish_stage(stage,dest):
    dest.mkdir()
    for n in sorted(CASE_FILES):
        p=stage/n
        if p.exists() or p.is_symlink():
            data=safe_read(stage,n)
            (dest/n).write_bytes(data)

def seal_evidence(root,archive):
    require(root.is_dir() and not root.is_symlink(),"missing or unsafe evidence root")
    # Reject unexpected paths instead of silently including runner artifacts.
    actual=set()
    for base,dirs,files in os.walk(root,followlinks=False):
        for name in dirs:
            p=Path(base)/name;rel=p.relative_to(root).as_posix()
            require(not p.is_symlink() and rel in {"results",*(f"results/{n}" for n in LANES)},"unexpected evidence directory "+rel)
        for name in files:
            rel=(Path(base)/name).relative_to(root).as_posix()
            require(rel in ALLOWED,"unexpected evidence file "+rel)
            actual.add(rel)
    require(actual,"empty evidence")
    require(not archive.exists() and not archive.is_symlink(),"output archive already exists")
    total=0
    try:
        with zipfile.ZipFile(archive,"x",compression=zipfile.ZIP_DEFLATED) as z:
            for n in sorted(actual):
                data=safe_read(root,n);total+=len(data)
                require(total<=256*1024**2,"evidence aggregate bound")
                z.writestr(n,data)
    except BaseException:
        archive.unlink(missing_ok=True)
        raise

def run_case(zip_path,pin,case_base,out,probes,lane,flush=False):
    # Same disposable absolute path per case; never an ancestor/descendant of output.
    case=case_base/"case"
    require(not case.exists() and not case.is_symlink(),"case not fresh")
    case.mkdir(mode=0o700)
    stage=case/"stage"
    result=None;error=None
    try:
        result=snapshot(zip_path,pin,case,stage,probes,flush)
    except Exception as e:
        error=str(e)
    finally:
        stage.mkdir(exist_ok=True)
        (stage/"status.json").write_text(json.dumps(dict(lane=lane,flush_control=flush,success=error is None,error=error))+"\n")
        publish_stage(stage,out/lane)
        # No traversal of symlinked prefix entries; rmtree removes these as links.
        # Never reuse a case path if successful server quiescence was not attested.
        if not (case/"prefix").exists() or (stage/"quiesced.json").is_file():
            shutil.rmtree(case)
        else:
            raise ValueError("case retained outside evidence: server quiescence not verified")
    return result,error

def snapshot(zip_path,pin,case,out,probes,flush=False):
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
        write_top(prefix,out/"top-before-shutdown.json")
        if flush:
            invoke([wine,probes/"flush-prefix.exe"],env,out/"flush.log")
            require("PREFIX_FLUSH HKLM=0 HKCU=0 HKU_DEFAULT=0 OPEN=0" in (out/"flush.log").read_text(),
                    "flush witness missing")
            write_top(prefix,out/"top-after-explicit-flush.json")
        # Identical original shutdown flags in both lanes; explicit RegFlushKey
        # is the sole intentional diagnostic difference.
        shutdown=["--end-session","--kill","--shutdown","--force"]
        invoke([wine,"wineboot.exe",*shutdown],env,out/"shutdown.log")
        # Wait for genuine server termination and registry flush. A forced
        # server kill is only failure cleanup, never a successful snapshot.
        invoke([server,"-w"],env,out/"server-wait.log",45)
        ok=True
        (out/"quiesced.json").write_text('{"normal_wait":true}\n')
    finally:
        if not ok:
            # Both fallbacks are bounded to this case-owned prefix. Never
            # allow failed quiescence to produce a comparison.
            try:
                with (out/"server-kill.log").open("wb") as f:subprocess.run([server,"-k"],env=env,stdout=f,stderr=subprocess.STDOUT,timeout=15)
            finally:
                invoke([server,"-w"],env,out/"server-final-wait.log",30)
                (out/"quiesced.json").write_text('{"cleanup_wait":true}\n')
    require(ok,"prefix not quiescent")
    write_top(prefix,out/"top-after-shutdown.json")
    absent=[]
    for name in HIVES:
        src=prefix/name
        if not src.is_file() or src.is_symlink():
            absent.append(name);continue
        require(src.stat().st_size<=64*1024**2,"raw hive size "+name)
        shutil.copyfile(src,out/name)
    require(not absent,"hive missing "+",".join(absent))
    reg={name:registry((out/name).read_bytes(),"hive") for name in HIVES}
    for name in ("HKLM","HKCU","HKU-default"):reg[name]=registry((out/(name+".reg")).read_bytes(),"export")
    inv=inventory(prefix)
    require("drive_c/windows/system32" in inv and "drive_c/windows/syswow64" in inv,"missing expected architecture dirs")
    record={"registry":reg,"inventory":inv}
    (out/"snapshot.json").write_text(json.dumps(record,ensure_ascii=False,sort_keys=True)+"\n")
    return record

def main():
    if len(sys.argv)==4 and sys.argv[1]=="seal-evidence":
        seal_evidence(Path(sys.argv[2]),Path(sys.argv[3]));return 0
    require(len(sys.argv)==6,"usage: OLD NEW OUTPUT PROBES CASE_BASE")
    require(os.environ.get("RUNNER_ENVIRONMENT")=="github-hosted" and os.environ.get("GITHUB_ACTIONS")=="true","hosted only")
    require(set(Path("/proc/net/dev").read_text().splitlines()[i].split(":")[0].strip() for i in range(2,len(Path("/proc/net/dev").read_text().splitlines())))=={"lo"},"isolated network namespace required")
    old,new,out,probes,case_base=map(Path,sys.argv[1:])
    require(case_base.is_dir() and not case_base.is_symlink(),"unsafe case root")
    a,b=out.resolve(),case_base.resolve()
    require(a!=b and a not in b.parents and b not in a.parents and
            out.parent.resolve() not in b.parents and out.parent.resolve()!=b,"case/evidence overlap")
    out.mkdir()
    spec=importlib.util.spec_from_file_location("compare_install",Path(__file__).with_name("compare-install.py"))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    results={};errors={}
    for lane,path,pin in (("old",old,m.PINS[0]),("new",new,m.PINS[1])):
        record,error=run_case(path,pin,case_base,out,probes,lane)
        results[lane]=record;errors[lane]=error
        # Keep original failure as failure. Separate fresh control with explicit
        # flush and graceful shutdown cannot be accepted as the original route.
        if error and error.startswith("hive missing"):
            _,control_error=run_case(path,pin,case_base,out,probes,lane+"-flush-control",True)
            errors[lane+"-flush-control"]=control_error
    (out/"status.json").write_text(json.dumps(errors,indent=2)+"\n")
    if errors["old"] or errors["new"]:
        print(json.dumps(errors));return 2
    require((out/"old/version.log").read_text()==(out/"new/version.log").read_text(),"Wine version mismatch")
    results=compare(results["old"],results["new"])
    (out/"comparison.json").write_text(json.dumps(results,ensure_ascii=False,sort_keys=True)+"\n")
    print(json.dumps({"registry_changes":{k:len(v["key_or_value_diff"]) for k,v in results["registry"].items()},"file_changes":len(results["files"]),"classification":results["classification"]}))
    return 0
if __name__=="__main__":sys.exit(main())
