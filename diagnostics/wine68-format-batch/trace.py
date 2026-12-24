"""Exact official archive H264/MKV EOS diagnostic, with native graph and raw trace."""
import hashlib
import json
import os
import re
import subprocess as sp
import sys
import shutil
from pathlib import Path

PREVIOUS_CONTAINER = {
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

def sha(data):
    return hashlib.sha256(data).hexdigest()

def packet_witness(batch, fixture):
    doc = json.loads(batch.call(["ffprobe","-v","error","-select_streams","v:0",
        "-show_streams","-show_packets","-show_data_hash","sha256",
        "-show_entries","packet=pts,dts,duration,size,flags,data_hash:stream=codec_name,codec_type,width,height,pix_fmt,time_base,extradata_hash,has_b_frames,profile,level",
        "-of","json",fixture]))
    streams, packets = doc["streams"],doc["packets"]
    assert len(streams)==1 and len(packets)==12
    stream = {k:v for k,v in streams[0].items() if k not in ("tags","disposition")}
    assert stream["codec_name"]=="h264" and stream["width"]==160 and stream["height"]==120
    assert stream["has_b_frames"]>0 and re.fullmatch(r"SHA256:[0-9a-f]{64}",stream["extradata_hash"])
    assert all(re.fullmatch(r"SHA256:[0-9a-f]{64}",p["data_hash"]) and
               int(p["size"])>0 and "pts" in p and "duration" in p for p in packets)
    assert len({p["pts"] for p in packets})==12
    raw = batch.call(batch.ff+["-i",fixture,"-map","0:v","-pix_fmt","gray","-fps_mode","passthrough","-f","rawvideo","-"])
    assert len(raw)==12*19200
    ids=[]
    for j in range(12):
        value=0
        for i in range(6):
            pixel=raw[j*19200+60*160+12+24*i]
            assert pixel>180 or pixel<70
            if pixel>180: value |= 1<<i
        ids.append(value)
    return dict(stream=stream,packets=packets,decoded_gray_sha256=sha(raw),decoded_ids=ids,
                packet_metadata_sha256=sha(json.dumps(dict(stream=stream,packets=packets),
                                     sort_keys=True,separators=(",",":")).encode()))

def uid_observations(data):
    # IDs + one-byte EBML VINT size are only a helpful explanation of container variation.
    # The independently verified packet/content equality is the actual gate.
    values={}
    for key,marker,length in (("segment_uid",b"\x73\xa4\x90",16),("track_uid",b"\x73\xc5\x88",8)):
        pos=data.find(marker)
        if pos>=0 and pos+len(marker)+length<=len(data):
            values[key]=data[pos+len(marker):pos+len(marker)+length].hex()
    return values

def preflight(batch,out,tail):
    record=dict(tail=tail,previous_container_sha256=PREVIOUS_CONTAINER[tail],
                previous_picture_sequence="IBPBBPBBBPPP",previous_source_pts=[i*400000 for i in range(12)],
                copies=[],status="INCOMPLETE")
    file=out/f"fixture-tail{tail}.json"
    def save():
        file.write_text(json.dumps(record,indent=2))
    save()
    try:
        for attempt in (1,2):
            fixture,meta=batch.generate("video","h264","libx264","mkv",tail)
            path=Path(fixture)
            data=path.read_bytes()
            witness=packet_witness(batch,fixture)
            copy=out/f"fixture-tail{tail}-copy{attempt}.mkv"
            shutil.copyfile(path,copy)
            record["copies"].append(dict(container_sha256=sha(data),container_bytes=len(data),
                uid_observations=uid_observations(data),fixture=meta,**witness))
            save()
            assert sha(data)==meta["sha256"]
            assert meta["source_pts"]==record["previous_source_pts"]
            assert meta["pictures"]==record["previous_picture_sequence"]
            assert witness["decoded_ids"]==list(range(11))+[63 if tail else 11]
        first,second=record["copies"]
        fields=("stream","packets","packet_metadata_sha256","decoded_gray_sha256","decoded_ids")
        assert all(first[k]==second[k] for k in fields), "independently generated packets, metadata or decoded frames differ"
        record["original_container_identity_preserved"]=first["container_sha256"]==second["container_sha256"]==PREVIOUS_CONTAINER[tail]
        record["new_container_identity_equal"]=first["container_sha256"]==second["container_sha256"]
        a=(out/f"fixture-tail{tail}-copy1.mkv").read_bytes()
        b=(out/f"fixture-tail{tail}-copy2.mkv").read_bytes()
        record["changed_byte_offsets"]=[i for i,(x,y) in enumerate(zip(a,b)) if x!=y][:200]
        record["status"]="SEMANTIC_PROVENANCE_PASS"
        save()
        return fixture,second["fixture"]
    except BaseException as exc:
        record.update(status="PREFLIGHT_ERROR",error=repr(exc)); save()
        raise

def trace():
    import batch
    out = Path("results").resolve()
    dry = sys.argv[1:] == ["--fixtures"]
    rows = []
    fixtures={tail:preflight(batch,out,tail) for tail in (0,1)}
    (out/"summary.md").write_text("Fixture semantic provenance complete for both independently generated copies of both tails. Original container identity not required; see per-tail JSON. Runtime not yet completed.\n")
    for tail,(fixture,metadata) in fixtures.items():
        if dry:
            print("FIXTURE_ONLY", tail, metadata["sha256"])
            continue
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
        (out/"summary.md").write_text("H264/MKV DirectShow loss reproduced (both tails, PE32 and PE64), MF 4/4 control passed. Raw graph/decoder traces retained. Product gate remains failed.\n")
        print("H264_MKV_REPRODUCED_WITH_TRACE")
        # A deliberately reproduced regression is not a passing product gate.
        sys.exit(1)

if __name__ == "__main__":
    if sys.argv[1:] == ["--instrument"]:
        instrument()
    else:
        trace()
