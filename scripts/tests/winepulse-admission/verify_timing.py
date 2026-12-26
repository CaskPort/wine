#!/usr/bin/env python3
"""Compile exact diagnostic ring helpers extracted from applied Wine source."""
from pathlib import Path
import hashlib,sys,tempfile,subprocess,shutil
from verify import NEW_PULSE,PULSE_PATH,ROOT,sha
WITNESS="d318edcb9b6bc0dfde490cde406cb9598e727e3bff77acc41373a78bba17fe67"
PATCH="patches/winepulse-terminal-witness/0001-winepulse-bounded-existing-timing-witness.patch"

def main():
    src=Path(sys.argv[1]).resolve()/PULSE_PATH
    assert sha(src)==WITNESS
    s=src.read_text()
    a=s.index("#define TERMINAL_WITNESS_ROWS 64");b=s.index("\nstruct pulse_stream\n{",a)
    types=s[a:b]
    a=s.index("static uint64_t terminal_witness_now");b=s.index("\ntypedef struct _ACPacket",a)
    helpers=s[a:b]
    with tempfile.TemporaryDirectory(prefix="winepulse-witness.") as tmp:
        p=Path(tmp);old=p/PULSE_PATH;old.parent.mkdir(parents=True);shutil.copyfile(src,old)
        for flags in (("--check",),()):
            subprocess.run(["git","apply","--reverse",*flags,str(ROOT/PATCH)],cwd=p,check=True)
        assert sha(old)==NEW_PULSE
        for n,t in (("types.inc",types),("helpers.inc",helpers)):
            f=p/n;f.write_text(t+"\n");print(n,sha(f),flush=True)
        shutil.copyfile(Path(__file__).with_name("test_timing.c"),p/"test_timing.c")
        subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","test_timing.c","-o","test"],cwd=p,check=True)
        result=subprocess.run([p/"test"],cwd=p,check=True,capture_output=True,text=True)
        from timing_receipt import parse
        rows=parse(result.stderr,123,7)
        assert len(rows)==64 and rows[0]["seq"]==9 and rows[-1]["seq"]==72
        assert any(r["valid"] and r["since"]==-1 for r in rows)
        print(result.stdout,end="")
        print("EXACT_TIMING_RING_CONTROL_PASS")

if __name__=="__main__":main()
