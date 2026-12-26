import importlib.util,re,sys,pathlib
p=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(p.parent))
spec=importlib.util.spec_from_file_location("active",p)
a=importlib.util.module_from_spec(spec);spec.loader.exec_module(a)
def reject(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("accepted wrong packet/trace")
packets=[dict(id=40,pts=16400000,dts=16000000,size=495,key=True,pos=19364),
         dict(id=43,pts=17600000,dts=16400000,size=178,key=False,pos=19928)]
assert a.map_packet(packets,16400000,1200000,0,178)["id"]==43
assert a.map_packet(packets,16400000,0,-400000,495)["id"]==40
reject(lambda:a.map_packet(packets,16400000,1200000,0,495))
reject(lambda:a.map_packet(packets+[packets[1]],16400000,1200000,0,178))
lines=["1111:trace:quartz:winedmo_demuxer_read_with_timestamps demuxer 0xA, stream ptr",
       "2222:trace:dmo:demuxer_seek demuxer 0xA, timestamp 0xfa3e80",
       "1111:trace:quartz:winedmo_demuxer_read_with_timestamps Got buffer ptr",
       "2222:trace:quartz:sink_EndFlush pin",
       "1111:trace:quartz:winedmo_demuxer_read_with_timestamps demuxer 0xA, stream ptr",
       "1111:trace:quartz:winedmo_demuxer_read_with_timestamps Got buffer ptr"]
assert a.intervals(lines,1,3,"demux","0xA")==[dict(begin=0,end=2)]
assert not a.intervals(lines,3,5,"demux","0xA")
assert not a.intervals(lines,1,3,"demux","0xB")
assert not a.intervals(lines[:2],1,3,"demux","0xA")
callbacks=["1111:trace:quartz:read_callback stream 0x1, size 0x1000",
           "2222:trace:dmo:demuxer_seek demuxer 0xA, timestamp 0xfa3e80",
           "1111:trace:quartz:read_callback Read 0x1000 bytes from stream 0x1"]
assert a.intervals(callbacks,1,3,"callback")==[dict(begin=0,end=2)]
print("9 synthetic controls: exact packet identity, no fixed-frame offset, actual crossing vs absent/other demuxer/unfinished interval")
# Native packet landing versus later decoder failure; multi-pin control
# requires independent connected audio sample/segment transitions.
pts=[400000+400000*i for i in range(a.FRAMES)]
fixture=dict(target=16400000,pts=pts,packets=packets)
def sample(i,start):return f"SEEK_SAMPLE id={i} pts={pts[i]-start} end={pts[i]-start+400000} preroll=0 discontinuity=0 tid=1"
def seg(pin,start):return f'1111:trace:quartz:sink_NewSegment pin p L"{pin}":L"Input", start {start}, stop 15.36, rate 1.0.'
def flush(pin,phase):return f'2222:trace:quartz:sink_{phase}Flush pin p L"{pin}":L"Input".'
def trace(first,good,multi=False):
    out=['1111:trace:dmo:transform_create created transform 0xT codec=mpeg2video',seg("Video tap","0.0")]
    if multi:out += [seg("Audio tap","0.0"),"SEEK_AUDIO pts=0 end=400000 size=100 tid=5"]
    out += [sample(i,0) for i in range(3)]
    out += ["SEEK_CONTROL request target=16400000 old_position=1200000 tid=2",flush("Video tap","Begin")]
    if multi:out += [flush("Audio tap","Begin")]
    out += ["1111:trace:quartz:winedmo_demuxer_read_with_timestamps demuxer 0xA, stream ptr",
            "2222:trace:dmo:demuxer_seek demuxer 0xA, timestamp 0xfa3e80",
            "1111:trace:quartz:winedmo_demuxer_read_with_timestamps Got buffer ptr"]
    if not multi:out += ["2222:trace:dmo:mpeg2_eof_index_take MPEG2 EOF index take flags 0 valid 1 complete 0 keys 26 target 147600 last DTS 918000 selected 0."]
    out += [flush("Video tap","End")]
    if multi:out += [flush("Audio tap","End")]
    out += ["SEEK_CONTROL returned hr=00000000 target=16400000",seg("Video tap","1.64")]
    if multi:out += [seg("Audio tap","1.64"),"SEEK_AUDIO pts=0 end=400000 size=100 tid=5"]
    n=next(p for p in packets if p["id"]==first);p,d=n["pts"]-fixture["target"],n["dts"]-fixture["target"]
    out += [f"1111:trace:quartz:winedmo_transform_push_input transform 0xT data 0x1 size {n['size']} pts {p} dts {d}",
            f"1111:trace:dmo:transform_push_input transform 0xT size {n['size']} pts {p} flags {0x101 if n['key'] else 0x100:#x}"]
    out += [sample(i,fixture["target"]) for i in range(40 if good else 50,a.FRAMES)]
    out += ["SEEK_CONTROL completion hr=00000000 event=1"]
    return "\n".join(out)
r=a.analyze(trace(43,False),fixture,"single");assert r["first_boundary"]=="PACKET_LANDING" and not r["pass_exact"] and r["read_overlap"]
r=a.analyze(trace(40,False),fixture,"single");assert r["first_boundary"]=="VISIBLE_OUTPUT_OR_LATER" and not r["pass_exact"]
r=a.analyze(trace(40,True),fixture,"single");assert r["pass_exact"]
r=a.analyze(trace(40,True,True),fixture,"multi");assert r["pass_exact"]
reject(lambda:a.analyze(trace(40,True).replace("SEEK_CONTROL request","1111:warn:quartz:dmo_demux_thread Demuxer reached end of file\nSEEK_CONTROL request"),fixture,"single"))
reject(lambda:a.analyze(trace(40,True,True).replace("SEEK_AUDIO pts=0 end=400000 size=100 tid=5\n","",1),fixture,"multi"))
print("6 integrated synthetic trace controls: packet landing, later visible loss, full single/multiple pins, false EOF and absent audio rejected")
