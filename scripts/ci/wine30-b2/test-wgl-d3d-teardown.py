#!/usr/bin/env python3
import tempfile,unittest
from pathlib import Path
import wgl_d3d_teardown as t

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"log"
    def put(self,mode,rows):
        self.path.write_text("".join(f"WGLD3D {mode} {i} {s}\n" for i,s in rows))
    def test_complete(self):
        for mode in t.MODES:
            self.put(mode,[(i,s) for i in range(t.ROUNDS) for s in t.expected(mode)]+[(t.ROUNDS,"all_done")])
            self.assertEqual(t.parse(self.path,mode,0,None)["cycles_done"],t.ROUNDS)
    def test_destroy_window_timeout(self):
        mode="mixed9";p=t.expected(mode);self.put(mode,[(0,s) for s in p[:p.index("destroy_window_begin")+1]])
        self.assertEqual(t.parse(self.path,mode,None,"timeout or log overflow")["next_expected"][2],"destroy_window_end")
    def test_false_success(self):
        self.put("gl-only",[(0,"create_window_begin")])
        with self.assertRaisesRegex(ValueError,"false-success"): t.parse(self.path,"gl-only",0,None)
    def test_duplicate(self):
        self.put("gl-only",[(0,"create_window_begin")]*2)
        with self.assertRaisesRegex(ValueError,"order"): t.parse(self.path,"gl-only",0,None)
    def test_api_failure(self):
        self.put("gl-only",[(0,"create_window_begin"),(0,"failure:hwnd:1")])
        self.assertEqual(t.parse(self.path,"gl-only",1,None)["status"],"api_failure")
    def test_wrong_mode(self):
        self.put("mixed9",[(0,"create_window_begin")])
        with self.assertRaisesRegex(ValueError,"order"): t.parse(self.path,"mixedall",None,"stop")
if __name__=="__main__": unittest.main()
