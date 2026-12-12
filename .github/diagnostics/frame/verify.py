import re,sys
from pathlib import Path
backends=('wayland','x11')
if len(sys.argv)==3:
    assert sys.argv[2] in backends
    backends=(sys.argv[2],)
for backend in backends:
    for client in ('screen','desktop'):
        def read(mode):
            log=Path(sys.argv[1],f'{backend}-{client}-{mode}').read_text()
            rows=re.findall(r'read=(\d) ok=1 pattern=(\d+) white=(\d+) hash=(\w+)',log)
            assert [r[0] for r in rows]==['0','1'],log
            return [row[1:] for row in rows]
        base=read('off')
        assert base[0]==base[1] and base[0][0]=='0'
        assert read('declined')==base
        frame=read('frame')
        if backend=='wayland':
            assert base[0][1]=='921600'
            assert frame[0][:2]==('921600','0') and frame[1]==base[1]
        else:
            assert frame==base
        print(backend,client,'OK')
