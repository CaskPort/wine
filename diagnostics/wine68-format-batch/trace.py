"""Exact official archive H264/MKV EOS diagnostic, with native graph and raw trace."""
import hashlib
import json
import os
import re
import subprocess as sp
import sys
from pathlib import Path

EXPECTED = {
    0: "d8eeb3c0090b616a3cdd299ea4ac5458ca17f538a84ce464a11157fffb4ad1a3",
    1: "e5c84119335e757a746fc7aaa9e0a9f4d2a2b3f6a90adc0e174bdcc94b4ce916",
}

def instrument():
    path = Path("ds.c")
    source = path.read_text()
    insertion = """static void dump_graph(void) {
    IEnumFilters *it = NULL;
    IBaseFilter *f = NULL;
    OK(IGraphBuilder_EnumFilters(graph, &it));
    while (IEnumFilters_Next(it, 1, &f, NULL) == S_OK) {
        CLSID clsid;
        WCHAR str[40];
        OK(IBaseFilter_GetClassID(f, &clsid));
        MUST(StringFromGUID2(&clsid, str, 40));
        printf("FILTER_CLSID %ls\\n", str);
        IBaseFilter_Release(f);
    }
    IEnumFilters_Release(it);
}
"""
    needle = "int main(int argc, char **argv) {"
    anchor = "branch(split,&video); if(!automatic) branch(split,&audio);"
    assert source.count(needle) == source.count(anchor) == 1
    path.write_text(source.replace(needle, insertion + needle).replace(anchor, anchor + "\n    dump_graph();"))

def trace():
    import batch
    out = Path("results").resolve()
    dry = sys.argv[1:] == ["--fixtures"]
    rows = []
    for tail in (0, 1):
        fixture, metadata = batch.generate("video", "h264", "libx264", "mkv", tail)
        actual_hash = hashlib.sha256(Path(fixture).read_bytes()).hexdigest()
        assert actual_hash == metadata["sha256"] and metadata["pictures"].count("B") > 0
        if dry:
            print("FIXTURE_ONLY", tail, actual_hash)
            continue
        assert actual_hash == EXPECTED[tail], ("wrong hosted fixture", tail, actual_hash)
        for api in ("DS", "MF"):
            for bits in (32, 64):
                name = f"{api.lower()}{bits}-tail{tail}"
                args = [fixture] if api == "DS" else ["video", fixture]
                env = dict(os.environ, WINEDEBUG="-all,+quartz,+mfplat,+dmo,+loaddll,+strmbase")
                stdout, stderr = out/(name+".stdout"), out/(name+".trace")
                with stdout.open("wb") as a, stderr.open("wb") as b:
                    p = sp.run(["timeout","-k","3","27",os.environ["WINELOADER"],
                        f"./{api.lower()}{bits}.exe",*args],env=env,stdout=a,stderr=b,timeout=34)
                # Full trace preserved; a gigantic trace is not silently truncated.
                assert stderr.stat().st_size < 32_000_000, "trace too large"
                s = stdout.read_text(errors="replace").replace("\r","")
                t = stderr.read_text(errors="replace").replace("\r","")
                pattern = r"^QUARTZ_FRAME index=(\d+) id=(\d+)" if api=="DS" else r"^FRAME (\d+) (\d+)"
                ids = [int(x[1]) for x in re.findall(pattern,s,re.M)]
                expected=list(range(11))+[63 if tail else 11]
                actual_graph = re.findall(r"^FILTER_CLSID (\{[0-9A-Fa-f-]+\})$",s,re.M)
                # Keep diagnostic event indexes in addition to the full trace; do not infer causality from absence.
                events=[(i,l) for i,l in enumerate(t.splitlines(),1) if re.search(
                    r"dmo_wrapper.*(Init|init|eos)|sending EndOfStream|media_object_(Discontinuity|Flush|ProcessInput|ProcessOutput)|"
                    r"transform_(drain|push_input|get_output)|ProcessOutput\(\) returned|created transform|Found format|dmo_wrapper_sink_eos|"
                    r"transform_ProcessMessage",l)]
                (out/(name+".events")).write_text("\n".join(f"{i}: {l}" for i,l in events)+"\n")
                row=dict(api=api,bits=bits,tail=tail,fixture=metadata,rc=p.returncode,
                         ids=ids,expected=expected,actual_graph=actual_graph,events=len(events),
                         trace_sha256=hashlib.sha256(stderr.read_bytes()).hexdigest(),
                         status="PASS" if p.returncode==0 and ids==expected else "MISSING_OR_ERROR")
                rows.append(row)
                (out/"trace-matrix.json").write_text(json.dumps(rows,indent=2))
    if not dry:
        assert len(rows)==8 and all(r["events"] and r["rc"]==0 for r in rows)
        assert all(r["actual_graph"] for r in rows if r["api"]=="DS")
        assert all(r["status"]=="PASS" for r in rows if r["api"]=="MF"), "MF control changed"
        assert all(r["ids"]==list(range(10)) for r in rows if r["api"]=="DS"), "DS reproduction changed"
        print("H264_MKV_REPRODUCED_WITH_TRACE")
        # A deliberately reproduced regression is not a passing product gate.
        sys.exit(1)

if __name__ == "__main__":
    if sys.argv[1:] == ["--instrument"]:
        instrument()
    else:
        trace()
