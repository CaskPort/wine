"""Strict active sequence and phase parser controls, no audio backend required."""
import subprocess
import sys
import unittest
from runtime_gate import active_match,reset_match,signal,active,Pipe,NORMAL,TRIALS

class Controls(unittest.TestCase):
    def test_active_exact_and_bad(self):
        x=signal(1000,1);z=bytes(4*1000)
        active_match(z+x+z,x,[])
        active_match(z+x[:2000]+z+x[2000:]+z,x,[],need_gap=True)
        for bad in (x[4:],x[:-4],x[:400]+x[404:],x+x[:4],x[:400]+x[404:]+x[400:404]):
            with self.assertRaises(ValueError):active_match(z+bad+z,x,[])
        with self.assertRaises(ValueError):active_match(x,x,[],need_gap=True)
        self.assertEqual(active(x),x)
    def test_reset_exact_prefix_and_no_stale(self):
        old=signal(2000,1);new=signal(1200,2);z=bytes(4000)
        reset_match(z+old[:4000]+z+new+z,old,new,[])
        for bad in (old+new,old[:4000]+new+old[:4],old[4:4000]+new,old[:4000]+new[:-4],new):
            with self.assertRaises(ValueError):reset_match(bad,old,new,[])
    def test_pipe_phase_real_child(self):
        cmd="import sys; print('READY native',flush=True); assert sys.stdin.readline()=='GO\\n'; print('DONE 8',flush=True)"
        p=subprocess.Popen([sys.executable,"-u","-c",cmd],stdin=subprocess.PIPE,stdout=subprocess.PIPE)
        r=Pipe(p)
        try:
            _,line=r.line("READY native",2);self.assertEqual(line,"READY native")
            r.send("GO")
            m,_=r.line(r"DONE ([0-9]+)",2);self.assertEqual(m[1],"8")
            self.assertEqual(p.wait(timeout=2),0);r.finish()
            with self.assertRaises(ValueError):r.line("DONE",1)
        finally:r.close();p.stdin.close();p.stdout.close()
    def test_lane_inventory(self):
        self.assertEqual(len(NORMAL),8);self.assertEqual(len(set(NORMAL)),8)
        self.assertEqual(len(TRIALS),10);self.assertEqual(len(set(TRIALS)),10)
        for bits in (32,64):
            self.assertEqual({mode for _,b,mode in TRIALS if b==bits},{"force","pause","reset","rate"})

if __name__=="__main__":unittest.main()
