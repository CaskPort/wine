"""Bounded private PA call and Wine debug observations, independently retained."""
from pathlib import Path
from typing import NamedTuple
import re
from oracle import require

ROWS=4096
UNKNOWN_INDEX=2**32-1
CACHE_MAX_AGE_USEC=5000
EVENTS=("write","cork","flush","drain","disconnect","unref","timing","time","update")
ROW=re.compile(r"([1-9][0-9]{0,9}) ([0-9a-f]{1,16}) ([0-9]{1,10}) ([0-4]) ([0-9]{1,18}) ("+
               "|".join(EVENTS)+r") (-?[0-9]{1,18}) (-?[0-9]{1,10}) ([01]) ([01]) (-?[0-9]{1,19}) "
               r"(-?[0-9]{1,19}) ([0-9]{1,18}) ([0-9]{1,18}) (-?[0-9]{1,19})")

class Call(NamedTuple):
    pid:int; object:int; index:int; state:int; t:int; event:str
    arg:int; result:int; valid:int; playing:int; read:int; write:int
    sink:int; transport:int; age:int

def parse(raw,pid,index):
    require(0<len(raw)<=2_000_000 and raw.endswith("\n"),"private PA trace missing/oversize/truncated")
    calls=[]
    for line in raw.splitlines():
        m=ROW.fullmatch(line)
        require(m is not None,"malformed/overflow private PA trace")
        p,obj,i,state,t,event,*rest=m.groups()
        r=Call(int(p),int(obj,16),int(i),int(state),int(t),event,*map(int,rest))
        require(r.object>0 and r.t>0 and 0<=r.index<=UNKNOWN_INDEX and
                (r.index==UNKNOWN_INDEX or r.state==2),"PA stream identity invalid")
        require((r.event=="write" and 0<=r.arg<=64_000_000) or
                (r.event=="cork" and r.arg in (0,1)) or
                (r.event=="time" and 0<=r.arg<=60_000_000) or
                (r.event in ("flush","drain","disconnect","unref","timing","update") and r.arg==0),
                "PA stream argument invalid")
        if r.pid==pid: calls.append(r)
    objects={r.object for r in calls if r.index==index}
    require(len(objects)==1,"witnessed PA index object ambiguous/missing")
    obj=objects.pop()
    known={r.index for r in calls if r.object==obj and r.index!=UNKNOWN_INDEX}
    require(known=={index},"PA object has conflicting known indices")
    first=min(r.t for r in calls if r.object==obj and r.index==index)
    # Private object association alone is not an exact route on terminal
    # non-ready events. Preserve them with the index unknown explicitly.
    selected=[r for r in calls if r.object==obj and (r.index==index or
              (r.index==UNKNOWN_INDEX and r.t>=first and r.state!=2))]
    require(0<len(selected)<=ROWS,"selected PA rows missing/oversize")
    return sorted(selected,key=lambda r:r.t)

def recent_snapshot(r,t,last_write):
    # Only values from actual application's getter; never request a new
    # timing sample. A getter before the final write cannot describe its queue.
    if r is None: return "timing_getter=unobserved cached_pending_bytes=unknown"
    age=r.age+(t-r.t) if r.age>=0 else -1
    recent=bool(r.result==0 and r.valid and 0<=age<=CACHE_MAX_AGE_USEC and
                0<=r.read<=r.write and r.t>=last_write)
    return (f"timing_getter_before_event_us={t-r.t} cache_age_us={age} "
            f"cache_index_valid={r.valid} getter_after_last_write={str(r.t>=last_write).lower()} "
            f"recent_cache={str(recent).lower()} cached_pending_bytes={r.write-r.read if recent else 'unknown'} "
            f"cached_playing={r.playing if recent else 'unknown'} "
            f"cached_sink_usec={r.sink if recent else 'unknown'} "
            f"cached_transport_usec={r.transport if recent else 'unknown'}")

def pa_summary(raw,pid,index,bits):
    rows=parse(raw,pid,index)
    exact=[r for r in rows if r.index==index]
    writes=[r for r in exact if r.event=="write" and r.arg>0 and r.result==0]
    calls=" ".join(f"{e}_calls={sum(r.event==e for r in exact)}" for e in EVENTS)
    result=[f"pa_route_stream_match=true captured_calls={len(exact)} associated_unknown_index_calls={len(rows)-len(exact)} "
            f"successful_nonzero_writes={len(writes)} submitted_bytes_including_any_silence={sum(r.arg for r in writes)}",
            "pa_exact_calls "+calls]
    if not writes:
        return result+["pa_terminal_trace_complete=false reason=no_successful_write"],False
    last=writes[-1]
    failures=[r for r in exact if r.event not in ("timing","time","update") and r.result!=0]
    terminal=[r for r in rows if r.event=="disconnect"]
    exact_disconnect=[r for r in terminal if r.index==index and r.result==0]
    # "unref" is never proof of final release. Keep latest two and count
    # all, since libpulse may take/drop refs internally.
    term=[r for r in rows if r.t>=last.t and (r.event in ("flush","drain","disconnect") or
              (r.event=="cork" and r.arg==1))]
    unrefs=[r for r in rows if r.t>=last.t and r.event=="unref"]
    term=sorted(term+unrefs[-2:],key=lambda r:r.t)
    result.append(f"pa_post_last_write_unref_observed={len(unrefs)} not_final_reference_proof=true")
    if len(term)>16:
        result.append(f"pa_terminal_events_truncated={len(term)}")
        term=term[:8]+term[-8:]
    getters=[r for r in exact if r.event=="timing"]
    times=[r for r in exact if r.event=="time" and r.result==0]
    for r in [last]+term:
        g=next((v for v in reversed(getters) if v.t<=r.t),None)
        tm=next((v for v in reversed(times) if v.t<=r.t),None)
        result.append(f"pa_event={r.event} arg={r.arg} result={r.result} "
                      f"identity={'exact' if r.index==index else 'associated_unknown_index'} "
                      f"state_before_or_after={r.state} since_last_audio_write_us={r.t-last.t} "
                      f"last_observed_pa_time_usec={tm.arg if tm else 'unknown'} "+recent_snapshot(g,r.t,last.t))
    uncork=any(r.event=="cork" and r.arg==0 and r.result==0 for r in exact)
    completion=any(r.event==("cork" if bits else "drain") and
                   (not bits or r.arg==1) and r.t>=last.t and r.result==0 for r in exact)
    ok=(uncork and completion and not failures and len(terminal)==len(exact_disconnect)==1 and
        exact_disconnect[0].t>=last.t)
    result.append(f"pa_terminal_trace_complete={str(ok).lower()} uncork_observed={str(uncork).lower()} "
                  f"terminal_operation_observed={str(completion).lower()} "
                  f"exact_success_disconnects={len(exact_disconnect)} all_associated_disconnects={len(terminal)} "
                  f"failed_exact_playback_calls={len(failures)}")
    return result,ok

def wine_summary(path,frames):
    p=Path(path)
    require(0<p.stat().st_size<=16_000_000,"private Wine log missing/oversize")
    pos=[]; actions=[]
    for n,l in enumerate(p.read_text(errors="replace").splitlines()):
        m=re.search(r"trace:pulse:pulse_get_position\s+(0x[0-9a-fA-F]+|[0-9a-fA-F]+)\s+Position: ([0-9]{1,12})\s*$",l)
        if m: pos.append((n,m[1],int(m[2])))
        for name,token in (("stop","trace:mmdevapi:client_Stop"),("reset","trace:mmdevapi:client_Reset"),
                           ("wave_close","trace:winmm:WOD_Close")):
            if token in l: actions.append((n,name))
    streams=len({p for _,p,_ in pos})
    stop_after=[n for n,a in actions if a=="stop" and pos and n>pos[-1][0]]
    clock=pos[-1][2] if streams==1 and stop_after else "unknown"
    ok=bool(streams==1 and stop_after and any(a=="wave_close" for _,a in actions))
    return [f"wine_clock_last_before_stop={clock} expected_shared_bytes={frames*4} "
            f"position_calls={len(pos)} distinct_position_streams={streams}",
            "wine_terminal_order="+(",".join(a for _,a in actions[:16]) or "unobserved"),
            f"wine_terminal_debug_complete={str(ok).lower()}"],ok

def terminal_summary(raw_path,debug_path,pid,index,bits,frames):
    p=Path(raw_path)
    health=p.with_name(p.name+".healthy")
    out=[];pa_ok=debug_ok=False
    try:
        require(health.is_file() and not health.is_symlink() and health.stat().st_size==8 and
                health.read_bytes()==b"healthy\n","private PA trace append health unproven")
        require(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=2_000_000,
                "private PA trace missing/oversize")
        out,pa_ok=pa_summary(p.read_text(),pid,index,bits)
    except (ValueError,OSError,UnicodeError) as exc:
        out.append("pa_trace_unknown="+(str(exc) if type(exc) is ValueError else type(exc).__name__)[:160])
    if bits:
        try:
            debug,debug_ok=wine_summary(debug_path,frames)
            out.extend(debug)
        except (ValueError,OSError,UnicodeError) as exc:
            out.append("wine_trace_unknown="+(str(exc) if type(exc) is ValueError else type(exc).__name__)[:160])
    else: debug_ok=True
    return out,pa_ok and debug_ok
