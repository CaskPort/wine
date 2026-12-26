"""Parse bounded source-level cached Pulse timing receipts; unknown stays unknown."""
import re
KEYS=("seq event status gen reqgen requs nowus ioseq reqioseq written lastpos held pending period rate frame started pastarted "
      "rebase underrun valid rc wc read write sinkus transportus playing since ok fail silenceok silencefail").split()
SIGNED={"status","written","lastpos","read","write","since"}
FLAG={"started","pastarted","rebase","underrun","valid","rc","wc","playing"}
U64=(1<<64)-1

def need(cond,msg):
    if not cond:raise ValueError(msg)

def parse(log,pid,index):
    # Accept only complete numeric lines from the exact independent route.
    # Other streams may have receipts, but never substitute any for this pair.
    need(len(log)<=1024*1024,"timing debug input too large")
    rows=[];begin=end=None;inside=False
    target=f"pid={pid} index={index} "
    for line in log.splitlines():
        if not line.startswith("CASKPORT_TIMING "):continue
        need(len(line)<=1024,"oversize timing line")
        if line.startswith("CASKPORT_TIMING begin "+target):
            m=re.fullmatch(r"CASKPORT_TIMING begin "+re.escape(target)+r"first=([0-9]+) last=([0-9]+)",line)
            need(m and begin is None and not inside,"duplicate/malformed timing begin")
            begin=tuple(map(int,m.groups()));inside=True
        elif line.startswith("CASKPORT_TIMING row "+target):
            need(inside,"timing row outside begin/end")
            fields=line[len("CASKPORT_TIMING row "+target):].split(" ")
            need(len(fields)==len(KEYS),"unexpected timing field count")
            row={}
            for item,key in zip(fields,KEYS):
                m=re.fullmatch(re.escape(key)+r"=(-?[0-9]{1,20})",item)
                need(m,"malformed timing field");v=int(m[1])
                need((-(1<<63)<=v<(1<<63)) if key in SIGNED else 0<=v<=U64,"timing numeric range")
                if key in FLAG:need(v in (0,1),"unexpected timing flag")
                row[key]=v
            need(1<=row["event"]<=13 and 0<row["rate"]<=768000 and 0<row["frame"]<=1024,"timing event/rate/frame")
            need(len(rows)<64,"oversize timing ring");rows.append(row)
        elif line.startswith("CASKPORT_TIMING end "+target):
            m=re.fullmatch(r"CASKPORT_TIMING end "+re.escape(target)+r"count=([0-9]+)",line)
            need(m and inside and end is None,"malformed timing end");end=int(m[1]);inside=False
    need(begin is not None and end is not None and not inside and 1<=end<=64,"missing/ambiguous timing ring")
    need(begin[1]-begin[0]+1==end==len(rows),"timing ring count mismatch")
    need([r["seq"] for r in rows]==list(range(begin[0],begin[1]+1)),"timing sequence mismatch")
    need(rows[-1]["event"]==13,"terminal release not witnessed")
    need(all(a["gen"]<=b["gen"] and a["nowus"]<=b["nowus"] for a,b in zip(rows,rows[1:])),"timing generation/time backwards")
    return rows

def fresh(r):
    # A corrected write-index may incorporate later writes; this is a
    # conservative diagnostic label, not a consumption or product oracle.
    return (r["event"]==10 and r["valid"] and not r["rc"] and not r["wc"] and r["gen"]==r["reqgen"] and r["ioseq"]==r["reqioseq"] and
            0<r["requs"]<=r["nowus"] and r["read"]>=0 and r["write"]>=0)

def report(rows,trace):
    for r in rows:
        status="usable_cached_snapshot" if fresh(r) else "unknown_or_not_timing"
        extra=""
        if fresh(r):
            # Keep raw fields; never assert sink consumed from a zero
            # queue alone. since=-1 remains unknown.
            extra=f" raw_queue_bytes={max(0,r['write']-r['read'])}"
            if not r["playing"] and r["since"]>=0:
                extra+=f" underrun_usec_floor={r['since']*1000000//(r['frame']*r['rate'])}"
        trace.append("timing "+status+" "+" ".join(f"{k}={r[k]}" for k in KEYS)+extra)
    trace.append(f"timing_rows={len(rows)} fresh_cached_rows={sum(bool(fresh(r)) for r in rows)}")
    need(any(r["event"]==12 and r["written"]==576000 and r["held"]==0 for r in rows),"logical final marker absent")
    need(any(fresh(r) for r in rows),"no generation-matched valid timing data")
