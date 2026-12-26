#!/usr/bin/env python3
"""Offline exact Git origin snapshot exporter and supplied-byte verifier."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import sys

OID=re.compile(r'[0-9a-f]{40}\Z')
MAX_OBJECT=32*1024*1024

class Invalid(ValueError):
    pass

def req(ok,reason):
    if not ok:
        raise Invalid(reason)

def oid(value):
    req(isinstance(value,str) and OID.fullmatch(value) and value!='0'*40,
        'expected nonzero full lowercase SHA-1 object ID')
    return value

def git_hash(kind,raw):
    return hashlib.sha1(kind.encode()+b' '+str(len(raw)).encode()+b'\0'+raw).hexdigest()

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def plain_path(path):
    p=PurePosixPath(path)
    req(path and str(p)==path and not p.is_absolute() and '..' not in p.parts and
        p.parts and path!='.' and '\\' not in path and
        all(ord(c)>=32 and ord(c)!=127 for c in path),
        'source path must be canonical relative POSIX path')
    return p

def canonical(path):
    path=path.absolute()
    req(path==path.resolve(strict=False),'symlinked path forbidden')
    return path

class Git:
    def __init__(self,repo):
        self.repo=canonical(repo)
        req(self.repo.is_dir(),'local repository not found')
        # No credential/remote helper environment, replace refs, lazy fetch,
        # optional locks, or network transport. These operations are read-only.
        self.env={k:os.environ[k] for k in ('PATH',) if k in os.environ}
        self.env.update(LC_ALL='C',GIT_CONFIG_NOSYSTEM='1',
                        GIT_CONFIG_GLOBAL=os.devnull,GIT_NO_REPLACE_OBJECTS='1',
                        GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',
                        GIT_PROTOCOL_FROM_USER='0',GIT_TERMINAL_PROMPT='0',
                        GIT_OPTIONAL_LOCKS='0')
        req(self.run('rev-parse','--show-object-format').strip()==b'sha1',
            'only SHA-1 Git repositories are supported')
        self.gitdir=Path(os.fsdecode(self.run('rev-parse','--absolute-git-dir').strip())).resolve()
        self.common=Path(os.fsdecode(self.run('rev-parse','--path-format=absolute',
                                             '--git-common-dir').strip())).resolve()
        bare=self.run('rev-parse','--is-bare-repository').strip()
        self.top=self.repo if bare==b'true' else Path(os.fsdecode(
            self.run('rev-parse','--show-toplevel').strip())).resolve()

    def run(self,*args):
        try:
            p=subprocess.run(['git','--no-replace-objects','-C',str(self.repo),
                              '-c','protocol.allow=never',*args],env=self.env,
                             stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE,timeout=30)
        except subprocess.SubprocessError as exc:
            raise Invalid('offline Git command failed') from exc
        req(p.returncode==0,'offline Git object/command unavailable: '+args[0])
        return p.stdout

    def object(self,kind,object_id):
        object_id=oid(object_id)
        req(self.run('cat-file','-t',object_id).strip()==kind.encode(),
            'unexpected Git object type')
        size=int(self.run('cat-file','-s',object_id))
        req(0<=size<=MAX_OBJECT,'Git object exceeds bound')
        raw=self.run('cat-file',kind,object_id)
        req(len(raw)==size and git_hash(kind,raw)==object_id,'Git object hash mismatch')
        return raw

    def commit(self,object_id):
        raw=self.object('commit',object_id)
        header=raw.split(b'\n\n',1)[0]
        tree=[x[5:].decode('ascii') for x in header.splitlines() if x.startswith(b'tree ')]
        parents=[x[7:].decode('ascii') for x in header.splitlines() if x.startswith(b'parent ')]
        req(len(tree)==1 and len(parents)==len(set(parents)),'invalid commit ancestry header')
        return oid(tree[0]),[oid(x) for x in parents]

    def find(self,tree,path):
        chain=[]
        parts=plain_path(path).parts
        for i,part in enumerate(parts):
            raw=self.object('tree',tree)
            chain.append(tree)
            target=part.encode('utf-8')
            matches=[]
            pos=0
            while pos<len(raw):
                sep=raw.find(b' ',pos)
                end=raw.find(b'\0',sep+1)
                req(pos<sep<end and end+21<=len(raw),'malformed tree record')
                mode,name=raw[pos:sep],raw[sep+1:end]
                child=raw[end+1:end+21].hex()
                if name==target:
                    matches.append((mode,oid(child)))
                pos=end+21
            req(pos==len(raw) and len(matches)==1,'path missing or ambiguous in Git tree')
            mode,child=matches[0]
            if i<len(parts)-1:
                req(mode==b'40000','non-directory path component (symlink or submodule)')
                tree=child
            else:
                req(mode in (b'100644',b'100755'),'source is not a regular Git blob')
                return dict(blob_oid=child,mode=mode.decode(),tree_chain=chain)
        raise Invalid('empty source path')

def read_snapshot(path):
    p=canonical(path)
    st=p.lstat()
    req(stat.S_ISREG(st.st_mode) and st.st_size<=MAX_OBJECT,
        'supplied snapshot not regular or too large')
    raw=p.read_bytes()
    req(len(raw)==st.st_size,'supplied file size changed')
    return raw

def authenticate(git,commit,path,parent=None,before=None,after=None):
    commit=oid(commit)
    plain_path(path)
    target_tree,parents=git.commit(commit)
    req(parents,'root commit has no origin parent')
    if parent is None:
        req(len(parents)==1,'merge requires explicit --parent')
        parent=parents[0]
    parent=oid(parent)
    req(parent in parents,'selected parent is not a direct parent of origin commit')
    parent_tree,_=git.commit(parent)
    rows={'before':git.find(parent_tree,path),'after':git.find(target_tree,path)}
    req((before is None)==(after is None),'both supplied snapshot paths are required')
    supplied=before is not None
    payloads={}
    for label,provided in [('before',before),('after',after)]:
        record=rows[label]
        expected=record['blob_oid']
        if supplied:
            raw=read_snapshot(provided)
            req(git_hash('blob',raw)==expected,label+' supplied bytes do not match Git blob OID')
        else:
            try:
                raw=git.object('blob',expected)
            except Invalid as exc:
                raise Invalid(label+' local blob export unavailable; supply exact bytes for verification: '+str(exc)) from exc
        record.update(bytes=len(raw),sha256=sha(raw))
        payloads[label]=raw
    return dict(schema=1,object_format='sha1',origin_commit=commit,
                origin_parent=parent,all_parents=parents,path=path,
                parent_tree=parent_tree,commit_tree=target_tree,
                byte_source='supplied-snapshot-matched-git-tree' if supplied else 'local-git-objects',
                snapshots=rows),payloads

def export(git,out,receipt,payloads):
    out=canonical(out)
    req(not any(out.is_relative_to(p) for p in (git.repo,git.top,git.gitdir,git.common)),
        'output must be outside source repository and Git directories')
    req(not out.exists() and not out.is_symlink(),'output directory already exists')
    out.mkdir(mode=0o700)
    for label in ('before','after'):
        with (out/(label+'.source')).open('xb') as f:
            f.write(payloads[label])
    with (out/'receipt.json').open('x',encoding='utf-8',newline='\n') as f:
        json.dump(receipt,f,sort_keys=True,indent=2)
        f.write('\n')

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo',type=Path,required=True)
    ap.add_argument('--commit',required=True)
    ap.add_argument('--parent',help='full direct parent SHA (required for merges)')
    ap.add_argument('--path',required=True,help='same relative source path in commit and parent')
    ap.add_argument('--before',type=Path,help='verify an existing pre-change snapshot')
    ap.add_argument('--after',type=Path,help='verify an existing post-change snapshot')
    ap.add_argument('--out-dir',type=Path,help='export local objects to a new directory outside source')
    args=ap.parse_args(argv)
    try:
        req(not args.out_dir or (args.before is None and args.after is None),
            'supplied-byte verification is read-only; cannot request export')
        git=Git(args.repo)
        receipt,payloads=authenticate(git,args.commit,args.path,args.parent,
                                      args.before,args.after)
        if args.out_dir is not None:
            export(git,args.out_dir,receipt,payloads)
        print(json.dumps(receipt,sort_keys=True,indent=2))
        return 0
    except (Invalid,OSError,UnicodeError,ValueError) as exc:
        print(json.dumps(dict(error=str(exc),status='UNVERIFIED'),sort_keys=True),file=sys.stderr)
        return 1

if __name__=='__main__':
    sys.exit(main())
