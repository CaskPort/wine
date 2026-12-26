#!/usr/bin/env python3
import json,tempfile,unittest
from pathlib import Path
import registry

class RegistryTests(unittest.TestCase):
    def make(self,p,arch='win32'):
        for n in registry.HIVES:
            (p/n).write_text('WINE REGISTRY Version 2\n#arch='+arch+'\n')
    def test_wait(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);ticks=[0.]
            def clock():return ticks[0]
            def sleep(s):
                ticks[0]+=s
                if ticks[0]>=.3:self.make(p)
            registry.wait_hives(p,p,1,clock,sleep)
            obs=json.loads((p/'passive-registry.json').read_text())
            self.assertFalse(obs[0]['valid']);self.assertTrue(obs[-1]['valid']);self.assertGreaterEqual(obs[-1]['elapsed_seconds'],.3)
    def test_missing_and_arch(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);self.make(p,'win64');self.assertFalse(registry.valid(registry.state(p)))
            self.make(p);self.assertTrue(registry.valid(registry.state(p)))
            (p/'user.reg').unlink();self.assertFalse(registry.valid(registry.state(p)))
            (p/'user.reg').write_text('wrong');self.assertFalse(registry.valid(registry.state(p)))
            (p/'user.reg').unlink();(p/'user.reg').symlink_to(p/'system.reg')
            with self.assertRaises(RuntimeError):registry.state(p)
    def test_timeout(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d);ticks=[0.]
            def sleep(s):ticks[0]+=s
            with self.assertRaisesRegex(RuntimeError,'not observed'):
                registry.wait_hives(p,p,.4,lambda:ticks[0],sleep)
            obs=json.loads((p/'passive-registry.json').read_text())
            self.assertEqual(obs[-1]['status'],'TIMEOUT');self.assertFalse(obs[0]['valid'])

if __name__=='__main__':unittest.main()
