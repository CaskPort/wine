#!/usr/bin/env python3
"""Extract the applied Wine code, compile native FFmpeg 6.1 and PE lock models.

Usage: test-read-idle.py <applied source> <FFmpeg 6.1.1 build> <exact current fixture.ts>.
The source tree must contain the applied 0115 patch.
"""
import hashlib
import pathlib
import shlex
import subprocess
import sys
import tempfile

def span(s,a,b):
    assert s.count(a)==1, a
    i=s.index(a)
    return s[i:s.index(b,i)]

def main():
    source=pathlib.Path(sys.argv[1]).resolve()
    ff=sys.argv[2]
    fixture=pathlib.Path(sys.argv[3]).resolve()
    # Fixture from authenticated run 51992967493, single 384-frame lane.
    assert hashlib.sha256(fixture.read_bytes()).hexdigest()=="42ba7758ad99be58a3ce6d6f10d0fa7a50b28f2946c952a514cdbef24cb43fc0"
    d=source/"dlls/winedmo"
    unix=(d/"unix_demuxer.c").read_text()
    pe=(d/"winedmo_quartz_parser.c").read_text()
    here=pathlib.Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="wine68-index-") as path:
        path=pathlib.Path(path)
        (path/"wine-index.inc").write_text(span(unix,"#define MPEG2_EOF_KEY_LIMIT","struct demuxer\n")+
            span(unix,"static void mpeg2_eof_index_create( struct demuxer *demuxer )\n{","static NTSTATUS demuxer_filter_packet"))
        (path/"wine-seek.inc").write_text(span(unix,"NTSTATUS demuxer_seek( void *arg )\n{","NTSTATUS demuxer_stream_lang"))
        (path/"pe-publish.inc").write_text(span(pe,"    eof_idle = filter->source_count == 1","    dmo_parser_wake_demux_thread(filter);"))
        (path/"pe-seek.inc").write_text(span(pe,"        /* Recheck after obtaining the active output's flushing_cs.","        if (status)\n"))
        (path/"pe-read.inc").write_text(span(pe,"        /* Acquire immediately before each native call, including retry.","        if (status == STATUS_BUFFER_TOO_SMALL)"))
        common=["gcc","-O2","-std=gnu11","-Wall","-Wextra","-Werror","-Wno-sign-compare","-I"+str(path)]
        native=path/"native"
        if ff=="system":
            args=shlex.split(subprocess.check_output(["pkg-config","--cflags","--libs","libavformat","libavcodec","libavutil"],text=True))
            subprocess.run(common+[str(here/"test-native-read-idle.c")]+args+
                ["-lm","-lpthread","-o",str(native)],check=True)
        else:
            ff=pathlib.Path(ff).resolve()
            subprocess.run(common+["-I"+str(ff),str(here/"test-native-read-idle.c")]+
                [str(ff/("lib"+x)/("lib"+x+".a")) for x in ("avformat","avcodec","avutil")]+
                ["-lm","-lz","-lpthread","-o",str(native)],check=True)
        subprocess.run([str(native),str(fixture)],check=True)
        pe_bin=path/"pe"
        subprocess.run(common+[str(here/"test-pe-read-idle.c"),"-o",str(pe_bin)],check=True)
        subprocess.run([str(pe_bin)],check=True)

if __name__=="__main__":
    main()
