"""Additional actual H264 DMO regression lanes, genuine synthetic inputs."""
import hashlib,json,os,re,shutil,subprocess as sp,sys
from decimal import Decimal
from pathlib import Path
out=Path('results').resolve()
def call(cmd,**kwargs): return sp.check_output(cmd,**kwargs)
def inspect(path,kind,fields):
    return json.loads(call(['ffprobe','-v','error','-select_streams','v:0','-show_'+kind,'-show_entries',kind[:-1]+'='+fields,'-of','json',str(path)]))[kind]
def pts(v):return int(Decimal(v)*10_000_000)
def fixture(name,options,expected):
    path=out/(name+'.mkv')
    sp.run(['ffmpeg','-y','-v','error','-i','source.mkv',*options,'-c:v','libx264','-g','12','-pix_fmt','yuv420p',str(path)],check=True)
    frames=inspect(path,'frames','best_effort_timestamp_time,pict_type')
    packets=inspect(path,'packets','pts_time,dts_time')
    assert [pts(x['best_effort_timestamp_time']) for x in frames]==expected,(name,frames)
    picture_types=''.join(x['pict_type'] for x in frames)
    input_pts=[pts(x['pts_time']) for x in packets]
    if name=='no-b':
        assert 'B' not in picture_types and input_pts==expected
    else:
        assert 'B' in picture_types and sorted(input_pts)==expected and input_pts!=expected
    if name=='long-b':
        assert max(a-b for a,b in zip(input_pts,input_pts[1:]))>2_000_000
    raw=call(['ffmpeg','-v','error','-i',str(path),'-map','0:v','-pix_fmt','gray','-fps_mode','passthrough','-f','rawvideo','-'])
    size=160*120
    ids=[]
    assert len(raw)==12*size
    for i in range(12):
        pixels=[raw[i*size+60*160+12+24*k] for k in range(6)]
        assert all(x<70 or x>180 for x in pixels)
        ids.append(sum(1<<k for k,x in enumerate(pixels) if x>180))
    assert ids==list(range(12)),(name,ids)
    return path,{'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'pts':expected,'ids':ids,'pictures':picture_types,'packet_pts':input_pts}
def validate(raw,trace,api,meta,rc):
    s=raw.decode(errors='replace').replace('\r','')
    t=trace.decode(errors='replace')
    expected=meta['pts']
    if api=='DS':
        actual=[tuple(map(int,x)) for x in re.findall(r'^QUARTZ_FRAME index=(\d+) id=(\d+) pts=(-?\d+) end=(-?\d+)$',s,re.M)]
        assert [x[:3] for x in actual]==[(i,i,v) for i,v in enumerate(expected)] and all(x[3]>x[2] for x in actual),(actual,expected)
        assert re.findall(r'^QUARTZ_OBS event=(\d+) video=(\d+) vad=(\d+) vspan=(\d+) badv=(\d+) ',s,re.M)==[('1','12','11',str(expected[-1]),'0')]
    else:
        actual=[tuple(map(int,x)) for x in re.findall(r'^FRAME (\d+) (\d+) (-?\d+)$',s,re.M)]
        assert actual==[(i,i,v) for i,v in enumerate(expected)] and re.findall(r'^EOS (\d+)$',s,re.M)==['12']
    assert rc==0
    ids=re.findall(r':trace:dmo:transform_create created transform (\S+) codec=h264\s*$',t,re.M)
    assert len(ids)==1
    identity=re.escape(ids[0])
    pairs=[tuple(map(int,x)) for x in re.findall(r':trace:quartz:winedmo_transform_push_input transform '+identity+r' data \S+ size \d+ pts (-?\d+) dts (-?\d+)$',t,re.M)]
    assert [p[0] for p in pairs]==meta['packet_pts']
    if api=='DS':assert all(p[1]==-9223372036854775808 for p in pairs)
    return {'frame_pts':expected,'packet_pts':[p[0] for p in pairs]}
def main():
    cases=[('no-b',['-bf','0'],[i*400000 for i in range(12)]),
           ('long-b',['-vf','setpts=5*PTS','-fps_mode','vfr','-bf','4','-b_strategy','0'],[i*2000000 for i in range(12)]),
           ('vfr',['-vf','setpts=PTS+floor(N/3)*40','-fps_mode','vfr','-bf','4','-b_strategy','0'],[i*400000+(i//3)*400000 for i in range(12)])]
    rows=[]
    for name,options,expected in cases:
        path,meta=fixture(name,options,expected)
        (out/(name+'.json')).write_text(json.dumps(meta,indent=2))
        if sys.argv[1:]==['--fixtures']:continue
        local=Path(path.name);shutil.copyfile(path,local)
        assert hashlib.sha256(local.read_bytes()).hexdigest()==meta['sha256']
        for api in ('DS','MF'):
            for bits in (32,64):
                stem=f'{name}-{api.lower()}{bits}'
                exe=f'./{api.lower()}{bits}.exe'
                env=dict(os.environ,WINEDEBUG='-all,+quartz,+dmo,+mfplat')
                args=[str(local)] if api=='DS' else ['video',str(local)]
                p=sp.run(['timeout','-k','3','25',os.environ['WINELOADER'],exe,*args],env=env,capture_output=True,timeout=32)
                assert len(p.stderr)<32_000_000
                (out/(stem+'.stdout')).write_bytes(p.stdout)
                (out/(stem+'.trace')).write_bytes(p.stderr)
                row={'case':name,'api':api,'bits':bits,'status':'FAIL','rc':p.returncode}
                try:row.update(validate(p.stdout,p.stderr,api,meta,p.returncode),status='PASS')
                except AssertionError as ex:row['reason']=str(ex)[:1600]
                rows.append(row)
                (out/'matrix.json').write_text(json.dumps(rows,indent=2))
    if sys.argv[1:]==['--fixtures']:
        print('H264_VARIANT_HOST_FIXTURES_PASS 3/3');return
    assert len(rows)==12 and all(r['status']=='PASS' for r in rows),rows
    print('H264_VARIANT_RUNTIME_PASS 12/12')
if __name__=='__main__':main()
