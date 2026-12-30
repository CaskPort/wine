import importlib.util,re,sys,pathlib
p=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(p.parent))
spec=importlib.util.spec_from_file_location("active",p)
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("accepted unproven read-idle seek")
pts=[400000+400000*i for i in range(a.FRAMES)]
packets=[dict(id=40,pts=16400000,dts=16000000,pts90=147600,dts90=144000,size=455,key=True,pos=16356),
         dict(id=43,pts=17600000,dts=16400000,pts90=158400,dts90=147600,size=146,key=False,pos=16920)]
fixture=dict(target=16400000,pts=pts,packets=packets)
def sample(i,start):return f"SEEK_SAMPLE id={i} pts={pts[i]-start} end={pts[i]-start+400000} preroll=0 discontinuity=0 tid=1"
def seg(start):return f'1111:trace:quartz:sink_NewSegment pin p L"Video tap":L"Input", start {start}, stop 15.36, rate 1.0.'
def trace(first=40,visible=40):
    out=['1111:trace:dmo:transform_create created transform 0xT codec=mpeg2video',seg("0.0")]
    out += [sample(i,0) for i in range(3)]
    out += ["SEEK_CONTROL request target=16400000 old_position=1200000 tid=2",
            '2222:trace:quartz:sink_BeginFlush pin p L"Video tap":L"Input".',
            '2222:trace:dmo:demuxer_seek demuxer 0xA, timestamp 0xfa3e80',
            '2222:trace:dmo:mpeg2_eof_index_take MPEG2 EOF index take flags 0x2 valid 1 complete 0 keys 27 target 147600 last DTS 936000 selected 1.',
            '2222:trace:dmo:demuxer_seek Read-idle MPEG2 TS indexed byte seek pts 147600 dts 144000 pos 16356',
            '2222:trace:quartz:sink_EndFlush pin p L"Video tap":L"Input".',
            "SEEK_CONTROL returned hr=00000000 target=16400000",seg("1.64")]
    n=next(p for p in packets if p["id"]==first);p,d=n["pts"]-fixture["target"],n["dts"]-fixture["target"]
    out += [f"1111:trace:quartz:winedmo_transform_push_input transform 0xT data 0x1 size {n['size']} pts {p} dts {d}",
            f"1111:trace:dmo:transform_push_input transform 0xT size {n['size']} pts {p} flags {0x101 if n['key'] else 0x100:#x}"]
    out += [sample(i,fixture["target"]) for i in range(visible,a.FRAMES)]
    return "\n".join(out+["SEEK_CONTROL completion hr=00000000 event=1"])
assert a.analyze(trace(),fixture,"single")["pass_exact"]
assert not a.analyze(trace(first=43,visible=50),fixture,"single")["pass_exact"]
assert not a.analyze(trace(visible=50),fixture,"single")["pass_exact"]
for old,new in [
    ("flags 0x2","flags 0"),
    ("valid 1","valid 0"),
    ("complete 0","complete 1"),
    ("selected 1","selected 0"),
    ("last DTS 936000","last DTS 144000"),
    ("pos 16356","pos 16920"),
    ("Read-idle","EOF-idle"),
    ("SEEK_CONTROL request","1111:warn:quartz:dmo_demux_thread Demuxer reached end of file\nSEEK_CONTROL request"),
    ("2222:trace:dmo:demuxer_seek Read-idle","2222:trace:dmo:unix_read_callback opaque 0x123, size 0x1000\n2222:trace:dmo:demuxer_seek Read-idle"),
    ("2222:trace:dmo:demuxer_seek Read-idle","2222:trace:dmo:demuxer_seek demuxer 0xA, timestamp 0xfa3e80\n2222:trace:dmo:demuxer_seek Read-idle")]:
    reject(lambda:a.analyze(trace().replace(old,new,1),fixture,"single"))
overlap=trace().replace("2222:trace:dmo:demuxer_seek demuxer",
    "1111:trace:quartz:winedmo_demuxer_read_with_timestamps demuxer 0xA, stream ptr\n2222:trace:dmo:demuxer_seek demuxer",1)
overlap=overlap.replace("2222:trace:dmo:demuxer_seek Read-idle",
    "1111:trace:quartz:winedmo_demuxer_read_with_timestamps Got buffer ptr\n2222:trace:dmo:demuxer_seek Read-idle",1)
reject(lambda:a.analyze(overlap,fixture,"single"))
reject(lambda:a.analyze(trace(),fixture,"multi"))
print("15 candidate controls PASS: exact I40 delivery, wrong packet/visible, wrong index eligibility/byte receipt, fallback, callback/overlap, EOF/multi exclusions")
