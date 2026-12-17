from batch import validate
row=dict(codec="mpeg2video",api="MF",kind="video",tail=0,source_pts=[i*400000 for i in range(12)])
def sample(ids):
    return "".join(f"FRAME {i} {k} {i*400000}\n" for i,k in enumerate(ids))+f"EOS {len(ids)}\n"
seq=list(range(12))
validate(row,sample(seq),"")
for ids in (seq[:-1],seq+[11],seq[:-1]+[10],seq[:-2]+[11,10]):
    try: validate(row,sample(ids),"")
    except ValueError: continue
    raise RuntimeError("bad tail accepted")
print("Passed EOF controls: full order, dropped, extra, duplicated, reordered")
