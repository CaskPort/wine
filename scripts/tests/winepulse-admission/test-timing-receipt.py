import unittest
from timing_receipt import KEYS,parse,report,fresh

def row(seq,event,**kw):
    d=dict.fromkeys(KEYS,0)
    d.update(seq=seq,event=event,rate=48000,frame=4,gen=1,reqgen=1,requs=50,nowus=100,
             written=576000,lastpos=576000)
    d.update(kw)
    return "CASKPORT_TIMING row pid=123 index=7 "+" ".join(f"{k}={d[k]}" for k in KEYS)
def log(*rows):
    return "\n".join([f"CASKPORT_TIMING begin pid=123 index=7 first=1 last={len(rows)}",*rows,
                      f"CASKPORT_TIMING end pid=123 index=7 count={len(rows)}"])
class Receipt(unittest.TestCase):
    def test_valid_unknown_and_counter(self):
        s=log(row(1,10,valid=1,read=500,write=960,since=-1),row(2,12),row(3,13))
        r=parse(s,123,7);trace=[];report(r,trace)
        self.assertTrue(fresh(r[0]));self.assertIn("raw_queue_bytes=460",trace[0]);self.assertNotIn("underrun_usec",trace[0])
        for kw in (dict(rc=1),dict(wc=1),dict(read=-1),dict(reqgen=0),dict(ioseq=1),dict(requs=101),dict(valid=0)):
            rr=parse(log(row(1,10,**dict(dict(valid=1,read=500,write=960)|kw)),row(2,12),row(3,13)),123,7)
            self.assertFalse(fresh(rr[0]))
            with self.assertRaises(ValueError):report(rr,[])
    def test_malformed_or_wrong_identity(self):
        s=log(row(1,10,valid=1),row(2,12),row(3,13))
        for bad in (s.replace("seq=2","seq=3"),s.replace("count=3","count=2"),s.replace("index=7","index=8"),s+"\n"+s,s.replace("valid=1","valid=3"),s.replace("rate=48000","rate=-1"),s.replace("event=13","event=12")):
            with self.assertRaises(ValueError):parse(bad,123,7)
if __name__=="__main__":unittest.main()
