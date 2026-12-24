#!/usr/bin/env python3
"""Advisory comparison of two independently sealed Wine WOW64 install archives; no extraction or execution."""
import argparse,sys,hashlib,zipfile,tarfile,subprocess,threading,posixpath,struct,stat,json,re
from pathlib import Path
def req(v,m):
    if not v: raise ValueError(m)
def sha(f):
    return hashlib.file_digest(f,"sha256").hexdigest()
def pe(b):
    def u16(i):return struct.unpack_from("<H",b,i)[0]
    def u32(i):return struct.unpack_from("<I",b,i)[0]
    def need(i,n):req(0<=i<=len(b) and 0<=n<=len(b)-i,"PE range")
    req(b[:2]==b"MZ","MZ")
    n=u32(60);need(n,24);req(b[n:n+4]==b"PE\0\0","PE signature")
    machine=u16(n+4);cnt=u16(n+6);sz=u16(n+20);o=n+24;need(o,sz)
    magic=u16(o);req(magic in (0x10b,0x20b),"PE magic");dd=96 if magic==0x10b else 112
    req(sz>=dd and (machine,magic) in ((0x14c,0x10b),(0x8664,0x20b)),"PE opt or machine")
    if u32(o+dd-4)==0:return machine,{}
    req(sz>=dd+8,"PE export dir")
    er,es=u32(o+dd),u32(o+dd+4)
    if not er: req(not es,"PE partial directory");return machine,{}
    req(es>=40 and 0<cnt<=128,"PE section count")
    sections=[]
    for i in range(cnt):
        p=o+sz+i*40;need(p,40)
        vs,va,rs,rp=struct.unpack_from("<4I",b,p+8)
        if rs:need(rp,rs)
        sections.append((va,vs,rs,rp))
    def loc(rva,nn):
        a=[(rp+rva-va,rs-(rva-va)) for va,vs,rs,rp in sections if va<=rva and rva-va+nn<=rs]
        req(len(a)==1,"PE unmapped/overlap RVA")
        p,k=a[0];need(p,nn);return p,k
    def st(rva,maxlen=None):
        p,k=loc(rva,1); end=b.find(b"\0",p,p+min(k,4096,maxlen if maxlen is not None else 4096))
        req(end>p,"PE unterminated export string");return b[p:end].decode("ascii")
    d,_=loc(er,40);base,nf,nn,fa,na,oa=struct.unpack_from("<6I",b,d+16)
    req(nf<=100000 and nn<=100000,"PE export table bound")
    addr=loc(fa,4*nf)[0] if nf else 0
    names=loc(na,4*nn)[0] if nn else 0
    ords=loc(oa,2*nn)[0] if nn else 0
    out={}
    for i in range(nf):
        r=u32(addr+4*i)
        if r:out[base+i]={"names":[],"forward":st(r,er+es-r) if er<=r<er+es else None}
    seen=set()
    for j in range(nn):
        name=st(u32(names+j*4)); ordinal=base+u16(ords+2*j)
        req(name not in seen and ordinal in out,"PE duplicate or invalid named export")
        seen.add(name);out[ordinal]["names"].append(name)
    for x in out.values():x["names"].sort()
    return machine,out
FIELDS=("source_sha","source_ref","repository","workflow","run_id","run_attempt",
        "patch_tree_sha","series_sha256","runtime_gate")
PIN_KEYS=set(FIELDS)|{"outer_sha256","inner_sha256","outer_bytes","inner_bytes"}
def manifest(pin):
    return "".join(f"{k}={pin[k]}\n" for k in FIELDS).encode()
def validate_pin(p):
    req(isinstance(p,dict) and set(p)==PIN_KEYS,"pin schema")
    for k,n in (("source_sha",40),("patch_tree_sha",40),("series_sha256",64),("outer_sha256",64),("inner_sha256",64)):
        req(isinstance(p[k],str) and re.fullmatch(f"[0-9a-f]{{{n}}}",p[k]),"invalid pin "+k)
    req(p["repository"]=="CaskPort/wine" and p["runtime_gate"]=="not_run","repository/runtime scope")
    ref=p["source_ref"]; wf=p["workflow"]
    req(isinstance(ref,str) and re.fullmatch(r"refs/(?:pull/[1-9][0-9]*/merge|heads/[A-Za-z0-9][A-Za-z0-9_./-]*)",ref)
        and ".." not in ref and "//" not in ref and not ref.endswith("/"),"source ref")
    req(isinstance(wf,str) and re.fullmatch(r"CaskPort/wine/\.github/workflows/[A-Za-z0-9_-]+\.ya?ml@"+re.escape(ref),wf),"workflow ref")
    for k in ("run_id","run_attempt"):
        req(type(p[k]) is int and 0<p[k]<2**63,"invalid "+k)
    for k,limit in (("outer_bytes",600_100_000),("inner_bytes",600_000_000)):
        req(type(p[k]) is int and 0<p[k]<=limit,"invalid "+k)
    return p
def unique_json(pairs):
    out={}
    for k,v in pairs:
        req(k not in out,"duplicate JSON key");out[k]=v
    return out
def load_pins(path):
    req(path.stat().st_size<=16384,"pin JSON size")
    data=json.loads(path.read_text(),object_pairs_hook=unique_json)
    req(isinstance(data,dict) and set(data)=={"schema","baseline","candidate"} and type(data["schema"]) is int and data["schema"]==1,"pin envelope")
    return validate_pin(data["baseline"]),validate_pin(data["candidate"])
def canon(n):
    if n in (".","./"):return "."
    if n.startswith("./"):n=n[2:]
    req(n and not n.startswith("/") and all(x not in ("",".","..") for x in n.split("/")) and "\\" not in n and all(ord(c)>=32 for c in n),"invalid path "+repr(n))
    return n
def scan(path,pin):
    validate_pin(pin)
    outer,inner,osz,isz=(pin[k] for k in ("outer_sha256","inner_sha256","outer_bytes","inner_bytes"))
    with path.open("rb") as f:req(path.stat().st_size==osz and sha(f)==outer,"outer seal")
    with zipfile.ZipFile(path) as z:
        info=z.infolist();req(len(info)==3 and {x.filename for x in info}=={"BUILD-INFO.txt","SHA256SUMS","wine-wow64.tar.zst"},"ZIP members")
        req(all(not x.is_dir() and ((x.external_attr>>16)&0o170000) in (0,stat.S_IFREG) and not x.flag_bits&1 for x in info),"ZIP types")
        info_bytes=manifest(pin)
        req(z.getinfo("BUILD-INFO.txt").file_size==len(info_bytes) and z.read("BUILD-INFO.txt")==info_bytes,"manifest")
        sums=f"{inner}  wine-wow64.tar.zst\n".encode();req(z.getinfo("SHA256SUMS").file_size==len(sums) and z.read("SHA256SUMS")==sums,"sums")
        req(z.getinfo("wine-wow64.tar.zst").file_size==isz,"inner size")
        p=subprocess.Popen(["zstd","-dc"],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        errors=[]; h=hashlib.sha256()
        def feed():
            try:
                with z.open("wine-wow64.tar.zst") as f:
                    while data:=f.read(1024*1024):h.update(data);p.stdin.write(data)
            except BaseException as e:errors.append(str(e))
            finally:p.stdin.close()
        th=threading.Thread(target=feed);th.start()
        entries={}; exports={};total=0
        try:
            with tarfile.open(fileobj=p.stdout,mode="r|") as t:
                for m in t:
                    n=canon(m.name);req(n not in entries,"duplicate "+n)
                    req(len(entries)<100_000 and not m.mode&0o6000 and m.size>=0,"invalid mode/size")
                    req(m.isreg() or m.size==0,"nonregular tar payload")
                    r={"mode":m.mode}
                    if m.isdir():r["type"]="dir"
                    elif m.issym() or m.islnk():
                        r.update(type="symlink" if m.issym() else "hardlink",target=m.linkname)
                        target=posixpath.normpath(posixpath.join(posixpath.dirname(n),m.linkname)) if m.issym() else canon(m.linkname)
                        req(m.linkname and "\\" not in m.linkname and not m.linkname.startswith("/") and all(ord(c)>=32 for c in m.linkname) and not target.startswith("/") and target!=".." and not target.startswith("../"),"escaping link "+n)
                        r["resolved"]=target
                    elif m.isreg():
                        total+=m.size;req(total<4*1024**3 and m.size<100*1024**2,"expanded size bound")
                        f=t.extractfile(m);req(f is not None,"no regular input")
                        if n.lower().endswith(".dll"):
                            data=f.read();req(len(data)==m.size,"truncated member")
                            try:
                                machine,table=pe(data)
                            except Exception as e:raise ValueError(f"{n}: {e}") from e
                            if "/i386-windows/" in n:req(machine==0x14c,"wrong PE32")
                            if "/x86_64-windows/" in n:req(machine==0x8664,"wrong PE64")
                            exports[n]=table
                            r["sha256"]=hashlib.sha256(data).hexdigest()
                        else:
                            hfile=hashlib.sha256(); length=0
                            while data:=f.read(1024*1024):
                                length+=len(data);hfile.update(data)
                            req(length==m.size,"truncated member")
                            r["sha256"]=hfile.hexdigest()
                        r.update(type="file",size=m.size)
                    else:raise ValueError("unsupported tar type "+n)
                    req(n!="." or r["type"]=="dir","root type")
                    entries[n]=r
                # Stream reader has consumed through logical end; require its
                # unconsumed buffered tail and subsequent bytes to be all zero.
                tail=0
                while rem:=t.fileobj.read(1024*1024):
                    tail+=len(rem);req(tail<=1024*1024 and not any(rem),"invalid tar tail")
            th.join();req(not errors and p.wait()==0 and h.hexdigest()==inner,"inner hash or zstd failure")
        except BaseException:
            p.kill();p.stdout.close();th.join();p.wait();raise
        finally:p.stdout.close()
    req("." in entries and entries["."]["type"]=="dir","missing archive root")
    folded={}
    for n,r in entries.items():
        key=n.casefold();req(key not in folded,"case collision "+n);folded[key]=n
        if n!=".":
            parent=posixpath.dirname(n) or "."
            req(parent in entries and entries[parent]["type"]=="dir","missing/non-directory parent "+n)
        if r["type"] in ("symlink","hardlink"):
            target=r["resolved"];seen={n}
            while target in entries and entries[target]["type"] in ("symlink","hardlink"):
                req(target not in seen,"link cycle");seen.add(target);target=entries[target]["resolved"]
            req(target in entries,"dangling link "+n)
            if r["type"]=="hardlink":req(entries[target]["type"]=="file","hardlink nonregular")
    return entries,exports
def compare(a,b):
    ae,ax=a;be,bx=b
    added=sorted(be.keys()-ae.keys());removed=sorted(ae.keys()-be.keys())
    type_or_target=[];changed=[]
    for n in sorted(ae.keys()&be.keys()):
        x,y=ae[n],be[n]
        if (x["type"],x.get("target"),x["mode"])!=(y["type"],y.get("target"),y["mode"]):type_or_target.append(n)
        if x!=y:changed.append(n)
    export=[]
    for n in sorted(ax.keys()|bx.keys()):
        x,y=ax.get(n,{}),bx.get(n,{})
        for o in sorted(x.keys()|y.keys()):
            if x.get(o)!=y.get(o):export.append([n,o,x.get(o),y.get(o)])
    return dict(added=added,removed=removed,type_mode_or_target=type_or_target,changed=changed,export_diff=export)
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pins",type=Path,required=True)
    parser.add_argument("--baseline",type=Path,required=True)
    parser.add_argument("--candidate",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    report={"schema":1,"advisory":True,"scope":"install manifest and DLL PE exports only"}
    try:
        ap,bp=load_pins(args.pins)
        report["baseline_pin"],report["candidate_pin"]=ap,bp
        a,b=scan(args.baseline,ap),scan(args.candidate,bp)
        result=compare(a,b)
        report.update(entries=[len(a[0]),len(b[0])],dlls=[len(a[1]),len(b[1])],
                      exports=[sum(map(len,a[1].values())),sum(map(len,b[1].values()))],
                      counts={k:len(v) for k,v in result.items()},diff=result)
    except (ValueError,KeyError,OSError,struct.error,UnicodeError,zipfile.BadZipFile,tarfile.TarError) as e:
        report["error"]=str(e)
        args.output.write_text(json.dumps(report,indent=2)+"\n")
        print("Install audit incomplete:",e,file=sys.stderr)
        return 2
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print("Install manifest audit (advisory):",report["counts"])
    return 0
if __name__=="__main__":sys.exit(main())
