"""Bounded private libpulse and Wine trace -> numerical terminal witnesses."""
from pathlib import Path
import re
from oracle import require

ROWS=4096
CACHE_MAX_AGE_USEC=5000 # shorter than observed 10-15 ms missing tails; not a product threshold
EVENTS=("write","cork","flush","drain","disconnect")
ROW=re.compile(r"([1-9][0-9]{0,9}) ([0-9]{1,10}) ([0-9]{1,18}) ("+"|".join(EVENTS)+
               r") (-?[0-9]{1,18}) (-?[0-9]{1,10}) ([01]) ([01]) (-?[0-9]{1,19}) (-?[0-9]{1,19}) ([0-9]{1,18}) ([0-9]{1,18}) (-?[0-9]{1,19})")

def parse(raw,pid,index):
    require(0<len(raw)<=2_000_000 and raw.endswith("\n"),"private PA trace missing/oversize/truncated")
    selected=[]
    for line in raw.splitlines():
        m=ROW.fullmatch(line)
        require(m is not None,"malformed/overflow private PA trace")
        p,i,t,event,arg,result,valid,playing,read,write,sink,transport,age=m.groups()
        p,i,t,arg,result,valid,playing,read,write,sink,transport,age=map(int,
            (p,i,t,arg,result,valid,playing,read,write,sink,transport,age))
        if p!=pid or i!=index: continue
        require(len(selected)<ROWS and t>0 and (not selected or t>=selected[-1][0]),
                "selected PA stream timeline invalid")
        require((event=="write" and 0<=arg<=64_000_000) or
                (event=="cork" and arg in (0,1)) or (event in ("flush","drain","disconnect") and arg==0),
                "PA stream argument invalid")
        require(result==0,"selected PA call failed")
        selected.append((t,event,arg,valid,playing,read,write,sink,transport,age))
    require(selected,"no interposer receipt for exact witnessed route")
    writes=[r for r in selected if r[1]=="write" and r[2]>0]
    require(writes,"no successful writes on witnessed route")
    require(any(r[1]=="cork" and r[2]==0 for r in selected),"route uncork missing")
    terminal=[r for r in selected if r[1]=="disconnect"]
    require(len(terminal)==1 and terminal[0]==selected[-1],"route disconnect missing/ambiguous")
    return selected,writes

def snapshot(r,base):
    t,event,arg,valid,playing,read,write,sink,transport,age=r
    recent=bool(valid and 0<=age<=CACHE_MAX_AGE_USEC and 0<=read<=write)
    # A cached positive gap is evidence of the snapshot only: no extrapolated
    # current value and no assumption that an empty stream means sink drained.
    pending=str(write-read) if recent else "unknown"
    return (f"pa_event={event} arg={arg} since_last_audio_write_us={t-base} "
            f"cache_age_us={age} cache_index_valid={valid} recent_cache={str(recent).lower()} "
            f"cached_pending_bytes={pending} cached_playing={playing if recent else 'unknown'} "
            f"cached_sink_usec={sink if recent else 'unknown'} cached_transport_usec={transport if recent else 'unknown'}")

def pa_summary(raw,pid,index,bits):
    rows,writes=parse(raw,pid,index)
    last=writes[-1]
    term=[r for r in rows if r[1] in ("flush","drain","disconnect") or (r[1]=="cork" and r[2]==1)]
    require(term[-1][0]>=last[0],"disconnect before final write")
    if bits:
        require(any(r[1]=="cork" for r in term),"Wine terminal cork missing")
    else:
        require(any(r[1]=="drain" for r in term),"native explicit drain missing")
    result=[f"pa_route_stream_match=true captured_calls={len(rows)} successful_nonzero_writes={len(writes)} "
            f"submitted_bytes_including_any_silence={sum(r[2] for r in writes)} "
            f"drain_calls={sum(r[1]=='drain' for r in rows)}"]
    result.append(snapshot(last,last[0]))
    result.extend(snapshot(r,last[0]) for r in term)
    require(len(result)<=32,"terminal operation count unexpectedly large")
    return result

def wine_summary(path,frames):
    p=Path(path)
    require(0<p.stat().st_size<=16_000_000,"private Wine log missing/oversize")
    pos=[]
    actions=[]
    for n,l in enumerate(p.read_text(errors="replace").splitlines()):
        m=re.search(r"trace:pulse:pulse_get_position\s+(0x[0-9a-fA-F]+|[0-9a-fA-F]+)\s+Position: ([0-9]{1,12})\s*$",l)
        if m: pos.append((n,m[1],int(m[2])))
        for name,token in (("stop","trace:mmdevapi:client_Stop"),("reset","trace:mmdevapi:client_Reset"),
                           ("wave_close","trace:winmm:WOD_Close")):
            if token in l: actions.append((n,name))
    require(pos and any(a=="stop" for _,a in actions) and any(a=="wave_close" for _,a in actions),
            "Wine position/stop/close debug witness missing")
    require(len({p for _,p,_ in pos})==1,"Wine position stream ambiguous")
    stop_after=[n for n,a in actions if a=="stop" and n>pos[-1][0]]
    require(stop_after,"Wine terminal stop after clock observation missing")
    before=[(n,v) for n,_,v in pos if n<stop_after[0]]
    return [f"wine_clock_last_before_stop={before[-1][1]} expected_shared_bytes={frames*4} "
            f"position_calls_before_stop={len(before)}",
            "wine_terminal_order="+",".join(a for _,a in actions[:16])]

def terminal_summary(raw_path,debug_path,pid,index,bits,frames):
    p=Path(raw_path)
    health=p.with_name(p.name+".healthy")
    require(health.is_file() and not health.is_symlink() and health.stat().st_size==8 and
            health.read_bytes()==b"healthy\n","private PA trace append health unproven")
    require(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=2_000_000,
            "private PA trace missing/oversize")
    out=pa_summary(p.read_text(),pid,index,bits)
    if bits: out.extend(wine_summary(debug_path,frames))
    return out
