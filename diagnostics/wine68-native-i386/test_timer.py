#!/usr/bin/env python3
import unittest
import timer

def lines(delay=30.01, handle='00ab', pid='0040', tid='0048'):
    return [
        '  5.100:0040:0044:trace:mountmgr:DriverEntry L"\\\\Registry\\\\Machine"\n',
        '  5.200:0040:0048:trace:reg:NtOpenKeyEx (00000000,L"\\\\Registry",2000000,12345678)\n',
        '  5.201:0040:0048:trace:reg:NtOpenKeyEx <- 00ab\n',
        f'{5.2+delay:.3f}:{pid}:{tid}:trace:reg:NtFlushKey key={handle}\n',
    ]

class Tests(unittest.TestCase):
    def test_positive(self):
        x=timer.events(lines())
        self.assertEqual(len(x['matches']),1)
        self.assertEqual(x['matches'][0]['from_root_seconds'],30.01)
        self.assertEqual(x['matches'][0]['from_driver_seconds'],30.11)
    def test_counterexamples(self):
        for source in (lines(20),lines(handle='00bc'),lines(pid='0041'),
                       lines(tid='004a'),lines()[1:],lines()[:2]+lines()[3:],
                       [s.replace('L"\\\\Registry",','L"\\\\Registry\\\\Machine",') for s in lines()],
                       [s.replace('<- 00ab','<- 0000') for s in lines()]):
            self.assertEqual(timer.events(source)['matches'],[])
    def test_error(self):
        x=timer.events(lines()+['35.250:0040:0048:err:mountmgr:registry_flush_thread Failed flushing registry.\n'])
        self.assertEqual(len(x['errors']),1)
    def test_marker(self):
        good={n:dict(present=True,header=True,arch=True) for n in timer.replay.HIVES}
        self.assertTrue(timer.witness(good,timer.MARKER+b'\n'))
        self.assertFalse(timer.witness(good,b'prefix '+timer.MARKER))
        good['system.reg']['arch']=False
        self.assertFalse(timer.witness(good,timer.MARKER))
    def test_server(self):
        x=dict(pid=1,start='100',exe='/x/wineserver')
        y=dict(pid=2,start='200',exe='/x/wineserver')
        self.assertTrue(timer.same_server([x],[x,y],2))
        self.assertFalse(timer.same_server([x],[y],2))
        self.assertFalse(timer.same_server([x],[dict(x,start='101')],2))
        self.assertFalse(timer.same_server([x],[x],1))

if __name__=='__main__':
    unittest.main()
