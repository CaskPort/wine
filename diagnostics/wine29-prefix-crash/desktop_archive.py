"""Exact old #68 and new #84 archive admission; unfilled candidate stops."""
import json,zipfile
import mode_archive as a
HEAD='7929f9d32999fb91ca1efdf96ad261f3f6d1da67'
RUN=52003188377
BASE='6412bf8f4074ee229683e0c9d69ae3b42361cbda'
TREE='6fbca10aaeb784642859f21b330d3087265a8733'
OLD_SHA='ad1b0cf08ffd368ccf4700d5d79b5652600149171cf843ee596ec763cf8404d4'
NEW_SHA='a23305590b4bd1ade4ead648e7446e852ec78f65a580ba2582e62f287c036e80'
REQ={'artifact','run','head','branch','merge','pr','patch_tree','series_sha','outer_size','outer_sha','inner_size','inner_sha','applied_winstation_sha','boot'}
def req(ok,msg):
    if not ok:raise ValueError(msg)

def validate_candidate(p):
    req(isinstance(p,dict) and set(p)==REQ,'candidate artifact unfilled or incomplete')
    req((p['pr'],p['head'],p['run'],p['applied_winstation_sha'])==(84,HEAD,RUN,NEW_SHA),'wrong exact #84 producer/source')
    req(all(a.positive(p[k],2**63-1) for k in ('artifact','run','pr')),'id field')
    req(all(a.hexn(p[k],40) for k in ('head','merge','patch_tree')) and all(a.hexn(p[k],64) for k in ('outer_sha','inner_sha','series_sha','applied_winstation_sha')),'seal syntax')
    req(a.positive(p['outer_size'],600*1024**2),'outer size')
    req(p['inner_size'] is None or (a.positive(p['inner_size'],600*1024**2) and p['inner_size']<p['outer_size']),'inner size')
    req(isinstance(p['branch'],str) and p['branch'].startswith('dot/') and all(c.isalnum() or c in '/-' for c in p['branch']),'branch')
    b=p['boot'];req(isinstance(b,dict) and set(b)=={'artifact','size','sha'} and a.positive(b['artifact'],2**63-1) and b['artifact']!=p['artifact'] and a.positive(b['size'],8*1024**2) and a.hexn(b['sha'],64),'boot pin')
    req((p['artifact'],p['branch'],p['merge'],p['patch_tree'],p['series_sha'],p['outer_size'],p['outer_sha'],p['inner_sha'],
         b['artifact'],b['size'],b['sha'])==
        (17934474924,'dot/fix-wine59-desktop-close-timeout','fce0a98aeffcc140f8e3ae2ba3f9cfd39e9200c0',
         '8400ec17c25f3fa505f28e3d8b943c3627ae55ef','92deba7fd6657a096df6594c521347c6613c68c48094e22d9b1704c0a75d3ae6',
         521554915,'f810392cfd0f5418eac6ab566fc971187c6c78f8981eeb77e485f51f1ae14caf',
         '23b644930958b1f93d4c256c1d22bfef3de7ba74cc92ca5a4c1afaab1c3246ec',
         17935732473,858,'a06e48233f8168b6fa28b29ffcc5ec86d04bcbba14949897db5b71dddc8790ff'),
        'wrong exact #84 archive/boot seal')
    return p

def read_pins(path):
    d=json.loads(path.read_text());req(set(d)=={'baseline','candidate'},'pin shape')
    b=d['baseline'];req(b['applied_winstation_sha']==OLD_SHA,'old affected source')
    a.validate({k:v for k,v in b.items() if k!='applied_winstation_sha'},'baseline')
    p=validate_candidate(d['candidate'])
    req(b['artifact']!=p['artifact'] and b['inner_sha']!=p['inner_sha'],'not independent packages')
    return d

def extract(path,pin,target,work):
    # If independent metadata lacks the candidate member byte count, exact
    # outer seal binds ZIP member count; derive only on hosted runner before
    # the existing strict extract/manifest/inner digest checks.
    prior=pin['inner_size']
    if prior is None:
        validate_candidate(pin)
        a.sealed(path,pin['outer_size'],pin['outer_sha'])
        with zipfile.ZipFile(path) as z:
            req(a.zip_members(z,601*1024**2)=={'BUILD-INFO.txt','SHA256SUMS','wine-wow64.tar.zst'},'candidate ZIP members')
            n=z.getinfo('wine-wow64.tar.zst').file_size
            req(a.positive(n,600*1024**2) and n<pin['outer_size'],'candidate member size')
        pin={**pin,'inner_size':n}
    r=a.extract(path,pin,target,work);r['inner_size_pre_pinned']=prior is not None
    return r

def download(pins,work,evidence):
    p=pins['candidate'];validate_candidate(p)
    # Check actual synthetic merge ancestry/tree separately from package claims.
    path=evidence/'candidate-merge.json';a.gh('git/commits/'+p['merge'],path)
    m=json.loads(path.read_text())
    req(m['sha']==p['merge'] and m['tree']['sha']==TREE and [x['sha'] for x in m['parents']]==[BASE,HEAD],'candidate merge parent/tree mismatch')
    path=evidence/'candidate-tree.json';a.gh('git/trees/'+TREE,path)
    t=json.loads(path.read_text())
    req(t['sha']==TREE and not t['truncated'] and [x['sha'] for x in t['tree'] if x['path']=='patches' and x['type']=='tree']==[p['patch_tree']],'candidate patch tree mismatch')
    a.download(pins,work,evidence)
