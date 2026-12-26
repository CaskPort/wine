#!/usr/bin/env python3
"""No Wine build: exact old callback snippets + authenticated MPEG2/MP2 fixture."""
import argparse,hashlib,shlex,subprocess,tempfile
from pathlib import Path
FIXTURE="189d2eb25b56355cb2d01db815054a03fee43c2e7df7cd1dd773fe00de3dd7dc"
SOURCE={
    "unix-callback.inc":("unixlib.c","static UINT64 seek_callback;","static void vlog(",
        "ec2fce0ce16241e30a29d21ec996c4bde9275871eb0579feb777a32ce2bae530"),
    "pe-callback.inc":("winedmo_quartz_parser.c","static NTSTATUS CDECL dmo_stream_seek_cb(",
        "/* ========================================================================\n * Format conversion:",
        "b9890a20eea93cab458faf7215ba7aada0d7d4c376960f11893550389136513c"),
    "byte-guard.inc":("unix_demuxer.c","static BOOL mpeg2_eof_byte_seek_read_free(",
        "static NTSTATUS demuxer_filter_packet",
        "581623a6a007a4ce3b41526d82cda3918c38b65c6c57c8175c9199c9e184a2ec"),
}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("source",type=Path,help="exact official #68 post-apply source")
    ap.add_argument("ffmpeg",help="system, or pinned FFmpeg 6.1.1 build root")
    ap.add_argument("fixture",type=Path)
    ns=ap.parse_args()
    fixture=ns.fixture.resolve()
    require(hashlib.sha256(fixture.read_bytes()).hexdigest()==FIXTURE,"wrong fixture")
    here=Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="wine68-multi-native-") as tmp:
        work=Path(tmp)
        for name,(file,start,end,digest) in SOURCE.items():
            text=(ns.source/"dlls/winedmo"/file).read_text()
            a=text.index(start);b=text.index(end,a);data=text[a:b].encode()
            require(hashlib.sha256(data).hexdigest()==digest,"unexpected source snippet "+file)
            (work/name).write_bytes(data)
        args=["gcc","-O2","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-sign-compare","-I"+str(work)]
        if ns.ffmpeg=="system":
            libs=shlex.split(subprocess.check_output(["pkg-config","--cflags","--libs","libavformat","libavcodec","libavutil"],text=True))
        else:
            root=Path(ns.ffmpeg).resolve()
            libs=["-I"+str(root)]+[str(root/("lib"+x)/("lib"+x+".a")) for x in ("avformat","avcodec","avutil")]+["-lz"]
        exe=work/"native"
        subprocess.run(args+[str(here/"test-native.c")]+libs+["-lm","-lpthread","-o",str(exe)],check=True,timeout=60)
        subprocess.run([str(exe),str(fixture)],check=True,timeout=60)
if __name__=="__main__":main()
