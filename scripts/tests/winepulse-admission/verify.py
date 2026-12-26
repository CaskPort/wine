#!/usr/bin/env python3
"""Verify actual applied admission patch against exact source counterexamples."""
import argparse
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile

OLD_PULSE="8f472b3356118fd97d661b91fffb9a0e8755c10f4fa8640f800e81ee7b219f95"
NEW_PULSE="6c7be10e860b2c93065b760a22e58b8ef14f1e5e0ed3e17a43e26320cde4d317"
WAVEFORM="6e33bb09d4d224c74dd950f8a5b5c4e56d9dc550b327f554292223ac6d6223d9"
PULSE_PATH="dlls/winepulse.drv/pulse.c"
PATCH_PATH="patches/winepulse-local-admission/0001-winepulse-bound-logical-retirement-by-local-pa-admission.patch"
ROOT=Path(__file__).resolve().parents[3]

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def function(s,start):
    i=s.index(start); a=s.index("{",i); depth=0
    for j in range(a,len(s)):
        if s[j]=="{": depth+=1
        elif s[j]=="}":
            depth-=1
            if depth==0: return s[i:j+1]
    raise ValueError("required function missing/unclosed")

def timer_block(s):
    timer=function(s,"static void pa_streams_timer_cb(")
    i=timer.index("            if (stream->dataflow == eRender)")
    j=timer.index("        if (stream->event)",i)
    block=timer[i:j].rstrip()
    assert block.endswith("        }")
    return block[:-len("        }")].rstrip()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("applied_source",type=Path)
    args=parser.parse_args()
    source=args.applied_source.resolve()
    new, wave=source/PULSE_PATH,source/"dlls/winmm/waveform.c"
    assert sha(new)==NEW_PULSE and sha(wave)==WAVEFORM, "wrong applied source revision"
    with tempfile.TemporaryDirectory(prefix="winepulse-admission.") as tmp:
        out=Path(tmp)
        baseline=out/PULSE_PATH
        baseline.parent.mkdir(parents=True)
        shutil.copyfile(new,baseline)
        # Reverse only the candidate in a disposable exact single-file
        # source tree. Never mutate the applied build checkout.
        for flags in (("--check",),()):
            subprocess.run(["git","apply","--reverse",*flags,str(ROOT/PATCH_PATH)],
                           cwd=out,check=True)
        assert sha(baseline)==OLD_PULSE,"baseline hash mismatch"
        old,newtext,ws=baseline.read_text(),new.read_text(),wave.read_text()
        original=timer_block(old); candidate=timer_block(newtext)
        before="""                    /* regardless of what PA does, advance one period */
                    adv_bytes = min(stream->period_bytes, stream->held_bytes);"""
        after="""                    /* Do not logically retire data that still waits in the local PA queue. */
                    adv_bytes = min(stream->period_bytes,
                            stream->held_bytes - min(stream->held_bytes, stream->pa_held_bytes));"""
        assert old.count(before)==1 and old.replace(before,after)==newtext, "unexpected source delta"
        assert original!=candidate
        wb=function(old,"static int write_buffer(")
        begin=wb.index("#define PROCESS_BUFFER(type)")
        end=wb.index("    case PA_SAMPLE_S32LE:")
        volume=wb[begin:end].replace("    case PA_SAMPLE_S16LE:","").replace("        break;","")
        volume+="\n#undef PROCESS_BUFFER\n"
        extracts={
            "pulse_write.inc":function(old,"static void pulse_write(struct pulse_stream *stream)\n"),
            "pulse_position.inc":function(old,"static NTSTATUS pulse_get_position(void *args)"),
            "wave_mark.inc":function(ws,"static WAVEHDR *WOD_MarkDoneHeaders("),
            "timer_original.inc":original,
            "timer_admitted_candidate.inc":candidate,
            "pulse_stop.inc":function(old,"static NTSTATUS pulse_stop(void *args)"),
            "pulse_reset.inc":function(old,"static NTSTATUS pulse_reset(void *args)"),
            "volume_s16.inc":volume,
        }
        for name,text in extracts.items():
            x=out/name;x.write_text(text+"\n")
            print(name,sha(x),flush=True)
        shutil.copyfile(Path(__file__).with_name("test.c"),out/"test.c")
        # Original Wine source compares UINT64 position with INT64
        # lastpos; suppress only that existing sign-compare warning.
        subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror",
                        "-Wno-sign-compare","test.c","-o","test"],cwd=out,check=True)
        subprocess.run([out/"test"],cwd=out,check=True)
    assert sha(new)==NEW_PULSE and sha(wave)==WAVEFORM,"source unexpectedly modified"
    print("EXACT_APPLIED_ADMISSION_EXTRACTION_PASS")

if __name__=="__main__":main()
