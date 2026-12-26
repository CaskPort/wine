"""Narrow, source-derived directory readiness and bounded client role witness."""
import os,stat
from pathlib import Path
import process
PATHS=('drive_c','drive_c/windows','drive_c/windows/system32','drive_c/windows/syswow64')
ROLES={'wineboot.exe','services.exe','winedevice.exe','explorer.exe','plugplay.exe',
       'svchost.exe','rpcss.exe','winemenubuilder','rundll32.exe','wine','wine64','wine-preloader'}
def req(ok,msg):
    if not ok:raise ValueError(msg)
def directory_state(prefix):
    out={}
    for rel in PATHS:
        p=prefix/rel
        try:st=p.lstat()
        except FileNotFoundError:out[rel]=False;continue
        req(stat.S_ISDIR(st.st_mode) and st.st_uid==os.getuid() and p.resolve()==p,'unsafe fixture directory '+rel)
        out[rel]=True
    return out

def prepare(prefix):
    req(prefix.is_dir() and not prefix.is_symlink() and prefix.resolve()==prefix and not list(prefix.iterdir()),'prefix not empty')
    (prefix/'drive_c').mkdir(mode=0o777)
    s=directory_state(prefix)
    req(s==dict.fromkeys(PATHS,False)|{'drive_c':True},'not minimal drive_c skeleton')
    return s

def server_ready(prefix):
    return all(directory_state(prefix).values())

def client_roles(state):
    out=[]
    for r in state['active']:
        if r['role']!='client' or not r['staged']:continue
        proc=Path('/proc')/str(r['pid'])
        role='UNREADABLE_OR_DEPARTED'
        try:
            a,first=process.proc_identity(proc)
            name=(proc/'comm').read_text().strip()
            b,last=process.proc_identity(proc)
            if a!='Z' and b!='Z' and first==last==r['start']:
                role=name if name in ROLES else 'OTHER_STAGED_CLIENT'
        except (OSError,ValueError,IndexError):pass
        out.append(dict(pid=r['pid'],start=r['start'],role=role))
    return out
