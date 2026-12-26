#!/usr/bin/env python3
"""Exact original #58/#68 RTSP projections, stricter count and cleanup gate."""
import re
from pathlib import Path
import json
import sys


def req(ok,label):
    if not ok:
        raise ValueError("RTSP81_GATE: "+label)


def validate_projection(startup,stall,header):
    a=startup.splitlines()
    b=stall.splitlines()
    req(len(a)==4 and len(b)==8,"exact projection count")
    req(a[0]=="RTSP_RUNTIME_ISOLATION mode=startup loopback-only=yes non-root=yes credential-empty=yes","startup namespace")
    req(bool(re.fullmatch(r"RTSP_FIXTURE mode=finite live=0 startup_waiting=[1-9][0-9]* advancing_frames=4",a[1])),
        "finite control advancing frames/WAITING")
    req(a[2]=="RTSP_FIXTURE mode=live live=1 startup_waiting=0 advancing_frames=4","live decode/suppress WAITING")
    req(a[3]=="RTSP_HOST_PASS: verified finite control and active live decoded frames","startup terminal")
    req(re.fullmatch(r"[0-9a-f]{64}",header) and b[0]=="RTSP_STALL_HEADER_SHA256 "+header,"generated header identity")
    expected=(("leaky","UNVERIFIED:no-proven-rtp-hold"),
              ("no-resume","UNVERIFIED:no-proven-rtp-resume"),
              ("none","STALL_AND_RECOVERY_OBSERVED"))
    rows={}
    for i,(mode,result) in enumerate(expected):
        req(b[1+2*i]==f"RTSP_STALL_ISOLATION mode={mode} loopback-only=yes non-root=yes credential-empty=yes",
            "namespace "+mode)
        pattern=rf"RTSP_STALL_CASE mode={mode} result={re.escape(result)} hold_ms=(\d+) rtp_min=(\d+) rtp_max=(\d+) rtp_end=(\d+) guest_frames=(\d+)"
        m=re.fullmatch(pattern,b[2+2*i])
        req(m,"case "+mode)
        hold,lo,hi,end,frames=map(int,m.groups())
        req(5500<=hold<=6000 and 0<lo<=hi<=end<=1000000 and 0<=frames<=1000000,"case bounds "+mode)
        if mode=="leaky":req(lo<hi and frames==0,"leaky negative")
        elif mode=="no-resume":req(lo==hi==end and frames==0,"no-resume negative")
        else:req(lo==hi<end and frames>=4,"same-flow true hold + actual decoded resume")
        rows[mode]=dict(hold_ms=hold,rtp_min=lo,rtp_max=hi,rtp_end=end,guest_frames=frames)
    req(b[7]=="RTSP_STALL_PASS same-flow=yes decoded-after-rtp=yes","stall terminal")
    return rows


def verify(evidence,header,final_cleanup=True):
    lanes=json.loads((evidence/"lane-status.json").read_text())
    req(set(lanes)=={"startup","stall"},"both lane statuses")
    for key,row in lanes.items():
        req(set(row)=={"rc","timeout","group_clean","root_scan_clean"} and row["rc"]==0
            and row["timeout"] is False and row["group_clean"] is True and row["root_scan_clean"] is True,
            "runtime/cleanup status "+key)
    if final_cleanup:
        req(json.loads((evidence/"cleanup.json").read_text())=={"owned_root_scan_clean":True,"private_root_removed":True}, "private root cleanup")
    return validate_projection((evidence/"startup.log").read_text(),
                               (evidence/"stall.log").read_text(),header)


if __name__=="__main__":
    if len(sys.argv)!=3:raise SystemExit(2)
    e=Path(sys.argv[1])
    rows=verify(e,sys.argv[2])
    (e/"acceptance.json").write_text(json.dumps({"status":"PASS","cases":rows,
        "abi":"PE64 RTSP; producer PE32/64 startup separately verified","scope":"synthetic loopback only"},indent=2)+"\n")
    print("RTSP81_EXACT_ARCHIVED_PRODUCT_RUNTIME_PASS")
