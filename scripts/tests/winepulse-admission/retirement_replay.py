"""Authenticated timing/monitor distinction; no production retirement policy."""
import copy, hashlib, json, re, sys, unittest, zipfile
from pathlib import Path
from timing_receipt import KEYS, parse, fresh
SHA='29cb04744d2d113568f0ea1f93e700bb0a9cfb9383e6170853f02d6160068e98'
PSHA='d318edcb9b6bc0dfde490cde406cb9598e727e3bff77acc41373a78bba17fe67'
PAYLOAD='3b7f1224f2f4077f43293ae63fb332cb710437eea9bcdffe80223c1863e4a453'

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def after_terminal_before_stop(rows):
    finals=[x for x in rows if x['event']==12]
    stops=[x for x in rows if x['event']==4 and finals and x['seq']>finals[-1]['seq']]
    assert len(finals)==len(stops)==1, 'ambiguous terminal/stop'
    fin,stop=finals[0],stops[0]
    assert fin['written']==fin['lastpos']==576000 and fin['held']==fin['pending']==0
    assert fin['ok']==576000 and fin['fail']==fin['silenceok']==fin['silencefail']==0
    assert fin['gen']==fin['reqgen'] and fin['ioseq']>fin['reqioseq']
    assert fin['valid']==0 and stop['gen']>fin['gen']
    eligible=[r for r in rows if fin['seq']<r['seq']<stop['seq'] and fresh(r) and
              r['gen']==fin['gen'] and r['ioseq']>=fin['ioseq'] and r['written']==fin['written']]
    return fin,stop,eligible

def read_rows(log):
    lines=log.splitlines()
    pid,index=next(re.fullmatch(r'timing_route_pid=([0-9]+) index=([0-9]+)',x).groups()
                   for x in lines if x.startswith('timing_route_pid='))
    data=[]
    for x in lines:
        if not x.startswith(('timing unknown_or_not_timing ','timing usable_cached_snapshot ')):continue
        _,label,*fields=x.split(' ')
        data.append((label,' '.join(fields[:len(KEYS)])))
    assert len(data)==64
    prefix=f'pid={pid} index={index} '
    raw='\n'.join([f'CASKPORT_TIMING begin {prefix}first={data[0][1].split()[0][4:]} last={data[-1][1].split()[0][4:]}',
                *(f'CASKPORT_TIMING row {prefix}'+d for _,d in data),f'CASKPORT_TIMING end {prefix}count={len(data)}'])
    rows=parse(raw,pid,index)
    assert all((label=='usable_cached_snapshot')==bool(fresh(row)) for (label,_),row in zip(data, rows))
    return rows

def exact_prefix(log,frames,mode):
    lines=log.splitlines()
    assert [x for x in lines if x.startswith('payload_sha256=')]==['payload_sha256='+PAYLOAD]
    assert 'CLOCK_COMPLETE bytes=576000 padding=0 submitted=144000' in lines
    assert 'STOP_RESET_RELEASED bytes=0 padding=0' in lines
    assert 'prefix_cleanup=QUIESCED' in lines
    last=next(x for x in lines[::-1] if x.startswith('exact_prefix_frames='))
    assert last.startswith(f'exact_prefix_frames={frames} ')
    assert ('single_missing_segment=exact' in last)==(frames==144000)
    if frames!=144000:
        assert 'single_missing_segment=tail' in last and f'first_missing_index={frames} last_missing_index=143999' in last
        assert lines[-1]=='NOT_VERIFIED reason=ordered active PCM mismatch'
    else:
        assert 'active_sha256='+PAYLOAD in lines and lines[-1]=='PASS'
        at=next(x for x in lines if x.startswith('at_clock_receipt_active_frames='))
        assert int(at.split()[0].split('=')[1])<frames
        assert 'held_complete_before_stop=true' in lines
        assert mode.endswith('monitor-hold')

def run(archive,source):
    assert archive.stat().st_size==30119 and digest(archive)==SHA
    assert digest(source)==PSHA
    txt=source.read_text()
    start=txt.index('static void pa_streams_timer_cb(');end=txt.index('static void pa_streams_timer_cb_destroy(',start); timer=txt[start:end]
    assert timer.index('pa_stream_update_timing_info(')<timer.index('terminal_witness_request(stream)')<timer.index('pulse_write(stream)')<timer.index('stream->held_bytes -= adv_bytes;')
    assert 'stream->held_bytes - min(stream->held_bytes, stream->pa_held_bytes)' in timer
    pos=txt[txt.index('static NTSTATUS pulse_get_position('):txt.index('static NTSTATUS pulse_set_volumes(')]
    assert '*params->pos = stream->clock_written - stream->held_bytes;' in pos
    assert 'terminal_witness_final(stream);' in pos
    out={};allrows={}
    want={(32,'immediate'):143040,(32,'monitor-hold'):144000,(32,'trace-immediate'):143040,(32,'trace-monitor-hold'):144000,
          (64,'immediate'):143280,(64,'monitor-hold'):144000,(64,'trace-immediate'):143520,(64,'trace-monitor-hold'):144000}
    with zipfile.ZipFile(archive) as z:
        assert len(z.namelist())==23 and len(set(z.namelist()))==23
        for (bits,mode),count in want.items():
            label=f'pe{bits}-{mode}';log=z.read(f'results/{label}-timing-witness.log').decode('ascii')
            exact_prefix(log,count,mode)
            if mode.startswith('trace-'):
                rows=read_rows(log);fin,stop,eligible=after_terminal_before_stop(rows);allrows[label]=rows
                assert bool(eligible)==mode.endswith('monitor-hold')
                out[label]={'terminal_seq':fin['seq'],'terminal_request_io':fin['reqioseq'],'terminal_io':fin['ioseq'],
                    'later_fresh_count':len(eligible),'actual_active_frames':count,'terminal_to_stop_usec':stop['nowus']-fin['nowus'],
                    'physical_consumption_assumed':False}
                if eligible:
                    empty=sum(r['read']==r['write'] and not r['playing'] for r in eligible)
                    assert empty==(0 if bits==32 else 2), 'unexpected queue-empty hold witness'
                    out[label]['queueempty_notplaying_count']=empty
            else:
                assert 'disabled_trace_absent=true' in log
                out[label]={'actual_active_frames':count}
        for n in ('reference','force-prewarm'):
            d=z.read(f'results/native-{n}-timing-witness.log').decode('ascii')
            assert f'active_sha256={PAYLOAD}' in d and d.endswith('PASS\n')
    return out,allrows

class Controls(unittest.TestCase):
    def test_mutations(self):
        actual=self.rows['pe64-trace-monitor-hold'];fin,stop,eligible=after_terminal_before_stop(actual)
        self.assertTrue(eligible)
        for key,val in [('valid',0),('rc',1),('wc',1),('reqgen',0),('reqioseq',0),('requs',0),('read',-1)]:
            rr=copy.deepcopy(actual)
            for r in rr:
                if r['seq'] in {x['seq'] for x in eligible}: r[key]=val
            self.assertFalse(after_terminal_before_stop(rr)[2],key)
        # 'Fresh' is neither physical playback nor safe to use after Stop.
        self.assertTrue(any(r['read']==r['write'] and r['sinkus']>0 for r in eligible))
        moved=copy.deepcopy(actual)
        for r in moved:
            if r['event']==4:r['seq']=fin['seq']+1
        self.assertFalse(after_terminal_before_stop(moved)[2])
        # Replaying event12 as if it were a timing receipt must reject it.
        self.assertFalse(fresh(fin))

if __name__=='__main__':
    assert len(sys.argv)==3
    out,Controls.rows=run(Path(sys.argv[1]),Path(sys.argv[2]))
    print(json.dumps(out,sort_keys=True))
    unittest.main(argv=[sys.argv[0]])
