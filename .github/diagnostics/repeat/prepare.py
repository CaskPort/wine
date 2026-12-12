from pathlib import Path
src=Path('.github/diagnostics/frame')
out=src.parent/'repeat'
s=(src/'pattern.h').read_text()
assert 'k<2' in s and '(x/80+y/90)' in s
s=s.replace('for(int k=0;k<2;k++){','''puts("READY"); fflush(stdout);
    for(int k=0;k<6;k++){
        if(getchar()!='R')return 7;
        DWORD start=GetTickCount();''').replace('BOOL ok=BitBlt','BOOL ok=BitBlt').replace('unsigned match=', 'DWORD elapsed=GetTickCount()-start; unsigned match=').replace('(x/80+y/90)','(x/80+y/90+(k==4))').replace('hash=%08x','hash=%08x ms=%lu').replace('white,hash);','white,hash,elapsed); fflush(stdout);')
(out/'pattern.h').write_text(s)
for name in ['screen.c','desktop.c']:(out/name).write_bytes((src/name).read_bytes())
s=(src/'run.sh').read_text().replace('$PWD/server/wineserver','$WINESERVER').replace('./wine wineboot','"$WINELOADER" wineboot').replace('$PWD/wine','$WINELOADER')
mark='    timeout 15 "$server" -k'
assert s.count(mark)==1
Path('packaged.sh').write_text(s.replace(mark,'''    for client in screen desktop; do
        r=$PWD/.github/diagnostics/repeat
        i686-w64-mingw32-gcc -Wall -Werror "$r/$client.c" -o "repeat-$client.exe" -luser32 -lgdi32
        timeout 45 python3 "$r/repeat.py" "$client"
    done
'''+mark))
