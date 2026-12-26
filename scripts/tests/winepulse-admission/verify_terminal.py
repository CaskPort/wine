#!/usr/bin/env python3
"""Exact applied-source control-flow oracle (local source supplied; no runtime claim)."""
import hashlib,sys,tempfile,subprocess,shutil
from pathlib import Path
from verify import OLD_PULSE,NEW_PULSE,WAVEFORM,PULSE_PATH,PATCH_PATH,ROOT,sha,function,timer_block

def extract(src,out):
    source=src/PULSE_PATH;wave=src/"dlls/winmm/waveform.c"
    assert sha(source)==NEW_PULSE and sha(wave)==WAVEFORM
    p=source.read_text();w=wave.read_text()
    # Reuse the existing regression's exact old/new extraction and fixture,
    # including actual source pulse_stop / reset and WOD_MarkDoneHeaders.
    baseline=out/PULSE_PATH;baseline.parent.mkdir(parents=True);shutil.copyfile(source,baseline)
    subprocess.run(["git","apply","--reverse","--check",str(ROOT/PATCH_PATH)],cwd=out,check=True)
    subprocess.run(["git","apply","--reverse",str(ROOT/PATCH_PATH)],cwd=out,check=True)
    assert sha(baseline)==OLD_PULSE;old=baseline.read_text()
    wb=function(p,"static int write_buffer(")
    volume=wb[wb.index("#define PROCESS_BUFFER(type)"):wb.index("    case PA_SAMPLE_S32LE:")].replace("    case PA_SAMPLE_S16LE:","").replace("        break;","")+"\n#undef PROCESS_BUFFER\n"
    push=function(w,"static void WOD_PushData(WINMM_Device *device)\n")
    a=push.index("    if(!device->first){");b=push.index("\n    hr = IAudioClient_GetBufferSize",a)
    empty=push[a:b].rstrip()
    close=function(w,"static HRESULT WINMM_CloseDevice(")
    a=close.index("    if(!device->stopped){");b=close.index("\n    if(device->acm_handle)",a)
    close=close[a:b].rstrip()
    release=function(p,"static NTSTATUS pulse_release_stream(")
    a=release.index("    if (stream->stream)");b=release.index("\n    if (stream->haptic_pcm)",a)
    release=release[a:b].rstrip()
    files={
        "pulse_write.inc":function(p,"static void pulse_write(struct pulse_stream *stream)\n"),
        "pulse_position.inc":function(p,"static NTSTATUS pulse_get_position(void *args)"),
        "wave_mark.inc":function(w,"static WAVEHDR *WOD_MarkDoneHeaders("),
        "timer_original.inc":timer_block(old),"timer_admitted_candidate.inc":timer_block(p),
        "pulse_stop.inc":function(p,"static NTSTATUS pulse_stop(void *args)"),
        "pulse_reset.inc":function(p,"static NTSTATUS pulse_reset(void *args)"),
        "volume_s16.inc":volume,"wod_empty.inc":empty,"winmm_close_stop.inc":close,
        "pulse_disconnect.inc":release,
    }
    for name,text in files.items():
        f=out/name;f.write_text(text+"\n");print(name,sha(f),flush=True)

def main():
    source=Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory(prefix="winepulse-terminal.") as tmp:
        out=Path(tmp);extract(source,out)
        for f in ("test.c","test_terminal.c"):shutil.copyfile(Path(__file__).with_name(f),out/f)
        subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-Werror","-Wno-sign-compare",
                        "test_terminal.c","-o","terminal"],cwd=out,check=True)
        subprocess.run([out/"terminal"],cwd=out,check=True)
    assert sha(source/PULSE_PATH)==NEW_PULSE and sha(source/"dlls/winmm/waveform.c")==WAVEFORM
    print("EXACT_TERMINAL_SOURCE_CONTROL_PASS")

if __name__=="__main__":main()
