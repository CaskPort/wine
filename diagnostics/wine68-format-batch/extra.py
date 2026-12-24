"""Additional format observations; unsupported API routes are not successes."""
import collections
import itertools
import json
import sys
import time
from pathlib import Path

import batch

FORMATS = (
    ("mpeg4", "mpeg4", "avi"), ("wmv2", "wmv2", "asf"),
    ("vp8", "libvpx", "webm"), ("hevc", "libx265", "mp4"),
    ("mjpeg", "mjpeg", "avi"), ("h264", "libx264", "mkv"),
)
OUT = Path("results").resolve()
DRY = sys.argv[1:] == ["--fixtures"]

def main():
    rows = [dict(kind="video", codec=c, encoder=e, ext=x, api=a, bits=bits,
                 tail=b, status="NOT_RUN", reason="pending")
            for c,e,x in FORMATS for b in (0,1) for a in ("DS","MF") for bits in (32,64)]
    assert len(rows) == 48
    def save():
        (OUT/"extra-matrix.json").write_text(json.dumps(rows,indent=1))
        counts=collections.Counter(r["status"] for r in rows)
        (OUT/"extra-summary.md").write_text("### Additional video formats (separate from original 24)\n"+str(dict(counts))+"\n\n"+
            "\n".join(f'{r["api"]}/{r["bits"]} {r["codec"]}/{r["ext"]} tail={r["tail"]}: {r["status"]} {r["reason"]}' for r in rows)+"\n")
    save()
    for key,group in itertools.groupby(rows, lambda r: tuple(r[k] for k in ("codec","encoder","ext","tail"))):
        group=list(group)
        try:
            f,meta=batch.generate("video",*key)
        except Exception as exc:
            for r in group:r.update(status="FIXTURE_FAILED",reason=str(exc)[:300])
            save()
            continue
        for r in group:
            r.update(meta,reason="fixture verified" if DRY else "")
            if not DRY:
                try:
                    batch.run(r,f)
                    if r["status"]=="PASS" and r.get("backend")!="winedmo transform":
                        r.update(status="UNATTRIBUTED",reason="API frames verified, winedmo not attributed")
                except Exception as exc:r.update(status="FAIL",reason=str(exc)[:300])
            else:r.update(status="FIXTURE_ONLY")
            save()
    if DRY:
        assert all(r["status"]=="FIXTURE_ONLY" for r in rows)
    else:
        assert all(r["status"]!="NOT_RUN" for r in rows)
        print("EXTRA_MATRIX_COMPLETE")
        # Genuine unsupported is distinctly tallied; any runtime or fixture error fails this lane.
        assert not any(r["status"] in ("FAIL","FIXTURE_FAILED") for r in rows)
        assert all(any(r["bits"]==bits and r["status"]=="PASS" for r in rows) for bits in (32,64)), "no attributed pass in an ABI"
        print("EXTRA_GATE_PASS")

if __name__=="__main__":main()
