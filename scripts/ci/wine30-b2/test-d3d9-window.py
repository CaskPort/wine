#!/usr/bin/env python3
import tempfile,unittest
from pathlib import Path
import d3d9_window as t

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"log"
    def put(self,mode,rows):
        count={};text=[]
        for i,s in rows:
            text.append(f"D3D9WIN {mode} {i} {s}\n")
            if s=="peek_message":
                n=count.get(i,0);text.append(f"MESSAGE {i} {n} 000f\n");count[i]=n+1
        self.path.write_text("".join(text))
    def test_complete(self):
        for mode in t.MODES:
            self.put(mode,[(i,s) for i in range(t.ROUNDS) for s in t.expected(mode,2)]+[(t.ROUNDS,"all_done")])
            self.assertEqual(t.parse(self.path,mode,0,None)["cycles_done"],t.ROUNDS)
    def test_create_timeout(self):
        mode="d3d9-two";self.put(mode,[(0,s) for s in t.expected(mode,1)]+[(1,"create_window_begin")])
        self.assertEqual(t.parse(self.path,mode,None,"stop")["next_expected"][2],"create_window_returned")
    def test_peek_timeout(self):
        self.put("d3d9-two",[(0,s) for s in ("create_window_begin","create_window_returned","drain_begin","peek_begin")])
        self.assertEqual(t.parse(self.path,"d3d9-two",None,"stop")["next_expected"][2],"peek_message OR peek_none")
    def test_dispatch_timeout(self):
        self.put("d3d9-two",[(0,s) for s in t.expected("d3d9-two",1)[:6]])
        self.assertEqual(t.parse(self.path,"d3d9-two",None,"stop")["next_expected"][2],"dispatch_end")
    def test_false_success(self):
        self.put("window-only",[(0,"create_window_begin")])
        with self.assertRaisesRegex(ValueError,"false-success"): t.parse(self.path,"window-only",0,None)
    def test_duplicate(self):
        self.put("window-only",[(0,"create_window_begin")]*2)
        with self.assertRaisesRegex(ValueError,"order"): t.parse(self.path,"window-only",0,None)
    def test_message_missing(self):
        self.put("window-only",[(0,s) for s in t.expected("window-only",1)])
        self.path.write_text(self.path.read_text().replace("MESSAGE 0 0 000f\n",""))
        with self.assertRaisesRegex(ValueError,"message IDs"): t.parse(self.path,"window-only",None,"stop")
    def test_api_failure(self):
        self.put("window-only",[(0,"create_window_begin"),(0,"failure:hwnd:1")])
        self.assertEqual(t.parse(self.path,"window-only",1,None)["status"],"api_failure")
if __name__=="__main__": unittest.main()
