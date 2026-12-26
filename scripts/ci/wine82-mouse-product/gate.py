#!/usr/bin/env python3
"""Independent strict receipt validator for the unchanged Sway mouse fixtures."""
from pathlib import Path
import importlib.util
import json
import re
import sys

CASES="L-single L-double R-single R-double M-single M-double X-single Y-single timeout distance chord leave-reenter up down left right capture release-outside OLE-copy OLE-reject caption repeat-caption resize".split()
TRACK="unsolicited parent same-thread-child cross-thread-child registration-after-leave rapid-reentry delayed-parent-pump delayed-child-pump nonclient hover-cancel".split()


def req(ok,label):
    if not ok:raise ValueError("MOUSE82_GATE: "+label)


def read(root,name):
    return (root/name).read_text()


def json_read(root,name):
    return json.loads(read(root,name))


def oracle_module(path):
    spec=importlib.util.spec_from_file_location("pinned_oracle",path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def validate_lanes(root,abi,oracle,hashes):
    req(read(root,"sway-version.txt").strip()=="sway version 1.11","exact Sway")
    startup=json_read(root,"startup/results.json")
    expected=[f"pe{abi}-wait",f"pe{abi}-fault",f"observer{abi}"]
    req(set(startup)==set(expected),"startup controls")
    for mode in ("wait","fault"):
        key=f"pe{abi}-{mode}";row=startup[key]
        req(row.get("case")==key and row.get("mapped") is False and row.get("drained") is True
            and row.get("rc")==0 and row.get("pass") is True,"startup "+mode)
        req(oracle.control(read(root,f"startup/{key}.stdout"),read(root,f"startup/{key}.stderr"),0,abi,mode),
            "actual raw startup "+mode)
    key=f"observer{abi}";obs=startup[key]
    req(obs.get("case")==key and obs.get("mapped") is True and obs.get("drained") is True and obs.get("rc")==0
        and obs.get("state")=="PUMP_ALIVE" and obs.get("status")=="00000001","startup observer")
    rect=obs.get("xdg_rect",{})
    req(rect.get("width")==500 and rect.get("height")==340,"actual xdg map geometry")
    observed=oracle.observed(read(root,f"startup/{key}.stdout"),read(root,f"startup/{key}.stderr"),0,True,abi)
    req(observed=={"state":"PUMP_ALIVE","tid":obs["tid"],"status":"00000001"},"raw startup observer")
    results=json_read(root,"matrix/result.json")
    req(set(results)==set(CASES) and all(v=="PASS" for v in results.values()),"all original 23 cases")
    req(read(root,"matrix/close.txt").strip()=="OBSERVER_COMPOSITOR_CLOSE_PASS","native compositor close")
    coords=json_read(root,"matrix/coordinate.json")
    req(coords["status"]=="PASS" and len(coords["samples"])==3,"three coordinate witnesses")
    for row,delta,client in zip(coords["samples"],[[-102,-18],[110,0],[-141,22]],[[144,65],[254,65],[113,87]]):
        req(row["delta"]==delta and row["client"]==row["cursor"]==client
            and row["legacy_count"]==row["raw_count"]==1,"raw/legacy coordinate exact witness")
    fg=[json.loads(x) for x in read(root,"matrix/foreground.jsonl").splitlines()]
    stages=["startup","coordinate-1","coordinate-2","coordinate-3"]+[
        case+"-"+edge for case in CASES for edge in ("before","after")]+["before-close"]
    req([x["stage"] for x in fg]==stages,"every foreground witness")
    req(all(all(row["foreground"][k]==1 for k in ("x","y","value")) for row in fg)
        and all(fg[0]["pointer_only"][k]==0 for k in ("x","y","value")),"foreground only raw")
    leave=json_read(root,"matrix/leave-raw.json")
    req(leave["status"]=="PASS" and leave["native_sequence"]==["leave","frame"]
        and leave["relative_wire_count"]==1 and leave["legacy_move_count"]==0 and len(leave["raw"])==1
        and leave["raw"][0]["name"]=="raw" and leave["raw"][0]["x"]==-210
        and leave["raw"][0]["y"]==0 and leave["raw"][0]["mask"]==0,"native leave raw only")
    handoff=[json.loads(x) for x in read(root,"matrix/moveresize-handoff.jsonl").splitlines()]
    req(len(handoff)==3 and [r["resize"] for r in handoff]==[False,False,True],"three independent handoff cases")
    for row in handoff:
        req(row["status"]=="PASS" and row["held_before_physical_release"] is True
            and row["held_after_physical_release"] is False
            and row["raw_left_before_physical_release"]==row["raw_left_through_followup"]==[1,2]
            and row["before_tick"]["keys"]==row["after_tick"]["keys"]==0,"exact delegated release witnesses")
    tracking=json_read(root,"tracking/tracking.json")
    req(set(tracking)==set(TRACK)|{"capture-observe"} and all(tracking[k]["status"]=="PASS" for k in TRACK)
        and tracking["capture-observe"]["status"]=="OBSERVED","tracking10 + capture observation only")
    ident=json_read(root,"tracking/identity.json")
    req(len(set(ident["hwnd"].values()))==3 and set(ident["tid"])=={"0","1","2"}
        and ident["tid"]["0"]==ident["tid"]["1"]!=ident["tid"]["2"] and len(ident["native_pointer_surface"])==2,
        "native observer root and separate thread identity")
    for lane,count in (("startup",4),("matrix",3),("tracking",3)):
        lines=read(root,lane+"/tested.sha256").splitlines()
        req(len(lines)==count,"exact tested artifact count "+lane)
        rows=[re.fullmatch(r"([0-9a-f]{64})  (.+)",ln) for ln in lines]
        req(all(rows),"malformed tested SHA256")
        req([(Path(x[2]).name,x[1]) for x in rows[:2]]==[("wine",hashes["wine"]),("wineserver",hashes["wineserver"])],
            "runtime binary hash mismatch "+lane)
        req("PE32+ executable" in read(root,lane+"/pe.txt") if abi==64 else
            "PE32 executable" in read(root,lane+"/pe.txt") and "PE32+ executable" not in read(root,lane+"/pe.txt"),"actual ABI "+lane)
    for lane in ("matrix","tracking"):
        req(read(root,lane+"/status.txt").strip()=="EXIT 0","actual "+lane+" exit")
    return {"abi":abi,"matrix_pass":23,"tracking_pass":10,"capture_observed":1,
            "startup":"PUMP_ALIVE","leave_raw":True,"handoff_pass":3,"coordinate_pass":3}


def main():
    if len(sys.argv)!=4:raise SystemExit(2)
    root,abi,oracle_path=Path(sys.argv[1]),int(sys.argv[2]),Path(sys.argv[3])
    hashes=json_read(root,"install-hashes.json")
    cleanup=json_read(root,"cleanup.json")
    req(set(cleanup)=={"startup","matrix","tracking"} and all(
        v=={"rc":0,"timeout":False,"process_group_clean":True,"private_temp_removed":True}
        for v in cleanup.values()),"unknown fixture cleanup")
    report=validate_lanes(root,abi,oracle_module(oracle_path),hashes)
    (root/"acceptance.json").write_text(json.dumps(report,indent=2)+"\n")
    print("MOUSE82_EXACT_RUNTIME_PASS",abi)


if __name__=="__main__":main()
