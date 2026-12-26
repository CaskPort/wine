#!/usr/bin/env python3
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('origin_lock',
    Path(__file__).resolve().parents[1]/'origin-lock.py')
origin=importlib.util.module_from_spec(spec)
spec.loader.exec_module(origin)

A='a'*40
B='b'*40
C='c'*40
PIN=f"""Origin-Repo: https://github.com/ValveSoftware/wine
Origin-SHA: {A}
Origin-Range: {B}..{A}
Origin-Base-SHA: {C}
"""
def definition(name, pin=''):
    return (f'Feature: {name}\nDescription: Legacy mention 123abcd\n'+pin).encode()

class PureTests(unittest.TestCase):
    def test_valid_and_unknown(self):
        defs={'one':definition('one',PIN),'two':definition('two')}
        series=b'one # comment\n# disabled\ntwo\n'
        raw=origin.generate(series,defs.__getitem__)
        self.assertEqual(raw,origin.generate(series,defs.__getitem__))
        x=json.loads(raw)
        self.assertEqual(x['counts'],dict(active=2,declared_unverified=1,unknown=1))
        self.assertEqual([e['patchset'] for e in x['entries']],['one','two'])
        self.assertEqual(x['entries'][0]['status'],'DECLARED_UNVERIFIED')
        self.assertEqual(x['entries'][0]['origin']['Origin-SHA'],A)
        self.assertEqual(x['entries'][1]['status'],'UNKNOWN')
        self.assertIsNone(x['entries'][1]['origin'])
        self.assertEqual(x['entries'][1]['definition_sha256'],origin.digest(defs['two']))
        origin.check(raw,raw)
    def test_legacy_series_names(self):
        name='ge-pending-registry_RRF_RT_REG_SZ-RRF_RT_REG_EXPAND_SZ'
        actual=json.loads(origin.generate((name+'\n').encode(),lambda n:definition(n)))
        self.assertEqual(actual['entries'][0]['patchset'],name)
    def test_snapshot(self):
        x=origin.origin_fields('one',definition('one',PIN.replace(f'{B}..{A}','none')))
        self.assertEqual(x['Origin-Range'],'none')
    def test_pin_negatives(self):
        for pin in (
            PIN.replace(f'Origin-SHA: {A}\n',''), PIN+f'Origin-SHA: {A}\n',
            PIN+'Origin-Extra: nope\n',PIN.replace('Origin-SHA','Origin-Sha'),
            PIN.replace('Origin-Repo:',' Origin-Repo:'),
            PIN.replace(f'Origin-SHA: {A}',f'Origin-SHA: {A[:12]}'),
            PIN.replace(f'Origin-SHA: {A}',f'Origin-SHA: {"0"*40}'),
            PIN.replace(f'Origin-Base-SHA: {C}','Origin-Base-SHA: master'),
            PIN.replace(f'{B}..{A}',f'{B}...{A}'),
            PIN.replace(f'{B}..{A}',f'{B}..{C}'),
            PIN.replace(f'{B}..{A}',f'{A}..{A}'),
            PIN.replace('https://github.com/ValveSoftware/wine','https://user@github.com/ValveSoftware/wine'),
            PIN.replace('https://github.com/ValveSoftware/wine','https://github.com/ValveSoftware/wine?ref=main'),
            PIN.replace('https://github.com/ValveSoftware/wine','https://github.com/../wine'),
            PIN.replace('https://github.com/ValveSoftware/wine','file:///tmp/wine'),
            PIN.replace('Origin-Repo: ','Origin-Repo:  '),
        ):
            with self.subTest(pin=pin),self.assertRaises(origin.Invalid):
                origin.origin_fields('one',definition('one',pin))
    def test_feature_and_series_negatives(self):
        for raw in (b'Description: none\n',b'Feature: wrong\n',
                    b'Feature: one\nFeature: one\n'):
            with self.assertRaises(origin.Invalid):
                origin.origin_fields('one',raw)
        for series in (b'one\none\n',b'../one\n',b'one two\n',b'# disabled\n'):
            with self.assertRaises(origin.Invalid):
                origin.generate(series,lambda n:definition(n))
    def test_stale_and_changed_fields(self):
        defs={'one':definition('one'), 'two':definition('two',PIN)}
        old=origin.generate(b'one\ntwo\n',defs.__getitem__)
        # The pre-A3 state is red when lock bytes are absent or stale.
        for actual in (b'',old[:-1],old.replace(b'UNKNOWN',b'MECHANICAL')):
            with self.assertRaises(origin.Invalid):
                origin.check(actual,old)
        # A new declaration, reordered series, or modified definition cannot
        # inherit the old lock. Generate and check fresh gives green.
        objs=[origin.generate(b'two\none\n',defs.__getitem__)]
        defs['one']=definition('one',PIN)
        objs.append(origin.generate(b'one\ntwo\n',defs.__getitem__))
        defs['one']=defs['one'].replace(b'Legacy mention',b'Changed description')
        objs.append(origin.generate(b'one\ntwo\n',defs.__getitem__))
        for new in objs:
            with self.assertRaises(origin.Invalid):
                origin.check(old,new)
            origin.check(new,new)

class FilesystemTests(unittest.TestCase):
    def test_cli_and_symlinks(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();patches=root/'patches';patches.mkdir()
            ps=patches/'one';ps.mkdir()
            series=patches/'series.conf';series.write_text('one\n')
            definition_path=ps/'definition';definition_path.write_bytes(definition('one'))
            lock=patches/'origins.lock'
            self.assertEqual(origin.main(['--root',str(root),'--check']),1)
            self.assertFalse(lock.exists())
            self.assertEqual(origin.main(['--root',str(root),'--generate']),0)
            raw=lock.read_bytes();mtime=lock.stat().st_mtime_ns
            self.assertEqual(origin.main(['--root',str(root),'--check']),0)
            self.assertEqual(lock.read_bytes(),raw)
            self.assertEqual(lock.stat().st_mtime_ns,mtime)
            definition_path.write_bytes(definition('one',PIN))
            self.assertEqual(origin.main(['--root',str(root),'--check']),1)
            self.assertEqual(lock.read_bytes(),raw)
            self.assertEqual(origin.main(['--root',str(root),'--generate']),0)
            self.assertEqual(origin.main(['--root',str(root),'--check']),0)
            outside=root/'outside';outside.write_bytes(b'untouched')
            lock.unlink();lock.symlink_to(outside)
            self.assertEqual(origin.main(['--root',str(root),'--generate']),1)
            self.assertEqual(outside.read_bytes(),b'untouched')
            lock.unlink()
            definition_path.unlink();definition_path.symlink_to(outside)
            self.assertEqual(origin.main(['--root',str(root),'--generate']),1)
            self.assertFalse(lock.exists())

if __name__=='__main__':
    unittest.main()
