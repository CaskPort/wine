#!/usr/bin/env python3
"""Replay exactly the #69 native-i386 v4 archive, without rebuilding Wine."""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess as sp
import sys
import zipfile
import archive
import runtime

HEAD = '1219414ddfb858eae2c5c324064b1443c318a405'
TREE = 'ce5e91dbc22b4b980024e7b60623d711215ab854'
RUN = '51639778198'
INNER = 'f68c21357f2235160b134b8b67eae5887a6fa82a7ceae2f36baa2eeb65df4ca4'
PINS = {
    'candidate': (17790229910, 334995510,
                  '5a30a0f0af6f1ad1e677357ec41276ce941d92dd138e12310b5936bc57866907'),
    'historical': (17792550286, 23914,
                   'd258d91b6c4e9110d2641b0fa4e26f41eaed3f523899eb058545414137c2b37c'),
}
EXPECTED = dict(status='PRE_RUNTIME_UNVERIFIED', base=archive.BASE, head=HEAD,
                tree=TREE, patch_tree='9bfadba8c5ce3e13c5858e7c0f77b5f89206ccbb',
                run=RUN, attempt='1', repository='CaskPort/wine',
                runner='ubuntu-24.04 native i386', patch_sha256=archive.PATCH,
                loader_blob=archive.LOADER, debug_patch_sha256=archive.DEBUG_PATCH,
                signal_i386_blob=archive.SIGNAL)
HIVES = ('system.reg', 'user.reg', 'userdef.reg')
RECEIPT = 'PREFIX_FLUSH HKLM=0 HKCU=0 HKU_DEFAULT=0 OPEN=0'

def req(ok, message):
    if not ok:
        raise RuntimeError(message)

def check_outer(kind, metadata, size, digest):
    aid, expected_size, expected_digest = PINS[kind]
    wf = metadata['workflow_run']
    req(metadata['id'] == aid and metadata['expired'] is False and
        metadata['size_in_bytes'] == expected_size == size and
        metadata['digest'] == 'sha256:' + expected_digest and digest == expected_digest and
        wf['id'] == int(RUN) and wf['head_sha'] == HEAD and
        wf['repository_id'] == wf['head_repository_id'] == 1389904798 and
        wf['head_branch'] == 'dot/diag-wine68-native-i386-v4', 'wrong artifact provenance')

def fetch(kind, work):
    aid, _, _ = PINS[kind]
    api = f'repos/CaskPort/wine/actions/artifacts/{aid}'
    metadata = json.loads(sp.check_output(['gh', 'api', api]))
    path = work / (kind + '.zip')
    with path.open('xb') as f:
        sp.run(['gh', 'api', api + '/zip'], stdout=f, check=True, timeout=180)
    check_outer(kind, metadata, path.stat().st_size, archive.sha(path))
    return path

def regular_zip(z, max_expanded):
    names = z.namelist()
    req(len(names) == len(set(names)) and sum(i.file_size for i in z.infolist()) <=
        max_expanded, 'unsafe ZIP size or duplicate')
    for info in z.infolist():
        mode = info.external_attr >> 16
        req('/' not in info.filename and '\\' not in info.filename and
            info.filename not in ('', '.', '..') and not info.is_dir() and
            stat.S_IFMT(mode) in (0, stat.S_IFREG), 'unsafe ZIP member')
    return set(names)

def historical(zpath, evidence):
    with zipfile.ZipFile(zpath) as z:
        req('runtime-step.log' in regular_zip(z, 4_000_000), 'missing historical log')
        raw = z.read('runtime-step.log')
    text = raw.decode()
    req('END fresh wineboot' in text and 'FileNotFoundError:' in text and
        '/fresh/system.reg' in text and 'NATIVE_COLD_BOOT_PASS' not in text and
        'NATIVE_PE32_TIB_AND_LIVE_ELF32_PASS' not in text and
        'NATIVE_THREAD_TEB_ASSERTIONS_PASS' not in text, 'historical failure not established')
    (evidence / 'historical-runtime-step.log').write_bytes(raw)

def prepare(work, evidence):
    historical(fetch('historical', work), evidence)
    zpath = fetch('candidate', work)
    with zipfile.ZipFile(zpath) as z:
        req(regular_zip(z, 650_000_200) == {'native-i386.tar.gz', 'SHA256SUMS'}, 'bundle set')
        req(z.read('SHA256SUMS') == (INNER + '  native-i386.tar.gz\n').encode(), 'inner receipt')
        p = work / 'native-i386.tar.gz'
        import shutil
        with z.open('native-i386.tar.gz') as src, p.open('xb') as dst:
            shutil.copyfileobj(src, dst)
    req(archive.sha(p) == INNER, 'wrong inner seal')
    dest = work / 'replay'
    manifest = archive.verify(p, EXPECTED, dest)
    (evidence / 'producer-seal.json').write_text(json.dumps(
        {k:v for k,v in manifest.items() if k != 'entries'}, sort_keys=True))
    req(archive.sha(p) == INNER, 'inner archive changed')
    return dest

def snapshot(prefix, evidence, boundary):
    summary = {}
    for name in HIVES:
        p = prefix / name
        if not p.exists() and not p.is_symlink():
            summary[name] = {'present':False}
            continue
        req(p.is_file() and not p.is_symlink() and p.resolve() == p and
            0 < p.stat().st_size <= 32_000_000, 'unsafe hive ' + name)
        raw = p.read_bytes()
        summary[name] = dict(present=True, sha256=hashlib.sha256(raw).hexdigest(),
                             size=len(raw), header=raw.startswith(b'WINE REGISTRY Version 2\n'),
                             arch=b'#arch=win32' in raw.splitlines())
        (evidence / (boundary + '-' + name)).write_bytes(raw)
    (evidence / (boundary + '.json')).write_text(json.dumps(summary, sort_keys=True))
    return summary

def valid_hives(summary):
    return all(summary[n].get('present') and summary[n].get('header') for n in HIVES) and summary['system.reg'].get('arch') is True

def check_flush(output):
    req(output.splitlines().count(RECEIPT) == 1 and
        sum(line.startswith('PREFIX_FLUSH ') for line in output.splitlines()) == 1,
        'wrong PE32 flush receipt')

def pe32(p):
    raw=p.read_bytes()
    req(len(raw)>64 and raw[:2]==b'MZ','not MZ')
    off=int.from_bytes(raw[60:64],'little')
    req(raw[off:off+6]==b'PE\0\0\x4c\x01' and raw[off+24:off+26]==b'\x0b\x01',
        'not PE32 i386')

def run_row(dest, ev, label, flush=None):
    row = ev / label
    row.mkdir()
    runtime.EVIDENCE = row
    stage = dest / 'stage/usr'
    wine = stage / 'bin/wine'
    server = stage / 'bin/wineserver'
    prefix = dest / ('fresh-' + label)
    home=dest / ('home-' + label)
    home.mkdir(mode=0o700)
    req(not prefix.exists() and not list(stage.rglob('x86_64-unix')), 'not isolated native')
    library, = stage.glob('lib*/wine/i386-unix/ntdll.so')
    env={k:v for k,v in os.environ.items() if k in ('DISPLAY','XAUTHORITY')}
    req(env.get('DISPLAY','').startswith(':') and Path(env['XAUTHORITY']).is_file(),'private X display required')
    env.update(HOME=str(home), PATH='/usr/bin:/bin', LC_ALL='C', WINEARCH='win32',
               WINEPREFIX=str(prefix), WINELOADER=str(wine), WINESERVER=str(server),
               WINEDEBUG='-all', WINEDLLOVERRIDES='mscoree,mshtml,winemenubuilder.exe=d',
               WINETEST_REPORT_SUCCESS='1', WINETEST_REPORT_FLAKY='1')
    report = dict(boot='NOT_RUN', immediate='NOT_RUN', explicit_flush='NOT_RUN',
                  natural_exit='NOT_RUN', native_probe='NOT_RUN', thread='NOT_RUN')
    try:
        runtime.run_stage('fresh wineboot', [wine,'wineboot.exe','-i'],
                          {**env,'WINEDEBUG':'-all,+wineboot,+setupapi,+mscoree'},80)
        report['boot']='EXIT_0'
        report['immediate']='HIVES_VALID' if valid_hives(snapshot(prefix,row,'immediate')) else 'HIVES_INVALID_OR_ABSENT'
        if flush is None:
            # -w is passive. Time out rather than force natural persistence.
            try:
                r=sp.run([server,'-w'],env=env,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=20)
                (row/'natural-wait.log').write_bytes(r.stdout[-16384:])
                report['natural_exit']='EXIT_0' if r.returncode==0 else 'WAIT_FAILED'
            except sp.TimeoutExpired:
                report['natural_exit']='WAIT_TIMEOUT'
            report['after_natural_wait']='HIVES_VALID' if valid_hives(snapshot(prefix,row,'after-natural-wait')) else 'HIVES_INVALID_OR_ABSENT'
            return report
        check_flush(runtime.run_stage('PE32 explicit flush', [wine,flush],env,35))
        report['explicit_flush']='RECEIPT_ZERO'
        req(valid_hives(snapshot(prefix,row,'after-explicit-flush')), 'explicit flush hives invalid or absent')
        report['after_explicit_flush']='HIVES_VALID'
        runtime.run_stage('native probe',[wine,dest/'probe.exe'],env,35,
                          lambda pid:runtime.verify_maps(pid,stage,library))
        report['native_probe']='PASS'
        result=runtime.run_stage('ntdll thread',[wine,dest/'ntdll_test.exe','thread'],env,120)
        runtime.check_thread((dest/'thread.c').read_text(),result)
        report['thread']='PASS'
        req(valid_hives(snapshot(prefix,row,'after-thread')),'hives invalid after thread')
        return report
    except Exception as exc:
        report['failure']=str(exc)
        raise
    finally:
        # Always preserve the distinct phase outcomes, even on failure.
        (row/'result.json').write_text(json.dumps(report,sort_keys=True))
        for action in ('-k','-w'):
            r=sp.run([server,action],env=env,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=30)
            (row/('cleanup'+action+'.log')).write_bytes(r.stdout[-16384:])
            req(r.returncode==0,'native cleanup failed')

def main(work, evidence, flush):
    req(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted','hosted only')
    work.mkdir(mode=0o700)
    evidence.mkdir(mode=0o700)
    pe32(flush)
    dest=prepare(work,evidence)
    for name in ('probe.exe','ntdll_test.exe'):
        pe32(dest/name)
    # Independently fresh prefixes: do not repair or reuse the historical row.
    baseline_error=None
    try:
        baseline=run_row(dest,evidence,'unflushed')
    except Exception as exc:
        baseline_error=str(exc)
        baseline={'failure':baseline_error}
    control=run_row(dest,evidence,'explicit-flush',flush)
    req(baseline_error is None,'unflushed baseline execution failed')
    req(control['native_probe']==control['thread']=='PASS','native controls incomplete')
    print('EXPLICIT_FLUSH_NATIVE_CONTROL_PASS; historical v4 unflushed gate remains FAIL.')
    print(json.dumps(dict(historical='FAIL_MISSING_SYSTEM_REG',unflushed=baseline,
                          explicit_flush=control),sort_keys=True))

if __name__ == '__main__':
    main(*(Path(x).resolve() for x in sys.argv[1:]))
