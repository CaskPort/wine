#!/usr/bin/env python3
"""Harness-only fake process controls; never counted as Wine product runs."""
import json,os,pathlib,subprocess,tempfile
worker=pathlib.Path(__file__).with_name("prep-worker.sh")
for method,scenario,expected in [
    ("synthetic","ok",0),("headless","ok",0),("synthetic","late-pipe",0),("synthetic","delayed-hives",0),("synthetic","boot-fail",53),
    ("synthetic","missing",1),("synthetic","bad-marker",1),("synthetic","quiesce-fail",99),
    ("synthetic","no-owner",0),("synthetic","kill-error",99),
]:
    with tempfile.TemporaryDirectory() as d:
        root=pathlib.Path(d)
        install=root/"install68"; (install/"bin").mkdir(parents=True)
        work=root/"sdl-control.12345678";work.mkdir()
        lane=root/"results"/"prep";lane.mkdir(parents=True)
        prefix=work/"prefix-test"
        fixture=root/"mock";fixture.mkdir()
        env=dict(os.environ,RUNNER_TEMP=d,CASKPORT_SDL_PREP="1",WINEPREFIX=str(prefix),
                 HOME=str(work),CASE=scenario,TEST_ORDER=str(work/"order.txt"))
        env.pop("UMOCKDEV_DIR",None)
        if method=="synthetic":env["UMOCKDEV_DIR"]=str(fixture)
        wine=install/"bin"/"wine"
        wine.write_text(r'''#!/usr/bin/env bash
set -eu
printf '%s\n' "${1##*/}" >> "$TEST_ORDER"
if [[ "$1" == wineboot.exe ]]; then
    mkdir -p "$WINEPREFIX/drive_c/windows/"{system32,syswow64}
    if [[ "$CASE" == boot-fail ]]; then exit 53; fi
    printf x > "$WINEPREFIX/drive_c/windows/system32/kernel32.dll"
    printf x > "$WINEPREFIX/drive_c/windows/system32/wow64.dll"
    if [[ "$CASE" != missing ]]; then printf x > "$WINEPREFIX/drive_c/windows/syswow64/kernel32.dll"; fi
    hives() { for hive in system.reg user.reg userdef.reg; do printf 'WINE REGISTRY Version 2\n[test]\n' > "$WINEPREFIX/$hive"; done; }
    if [[ "$CASE" == delayed-hives ]]; then (sleep .2; hives) & else hives; fi
    if [[ "$CASE" == late-pipe ]]; then
        (for i in {1..100}; do grep -Fxq server-k "$TEST_ORDER" && break; sleep .02; done; echo LATE_DESCENDANT_DRAINED) &
    fi
elif [[ "$CASE" == bad-marker ]]; then
    echo SDL_WINE_PE99_STARTED
else
    out="${1##*/}"; out="${out#pe}"; out="${out%.exe}"
    printf 'SDL_WINE_PE%s_STARTED\r\nSDL_WINE_EXIT_OK\r\n' "$out"
fi
''')
        wine.chmod(0o700)
        server=install/"bin"/"wineserver"
        server.write_text(r'''#!/usr/bin/env bash
set -eu
printf 'server%s\n' "$1" >> "$TEST_ORDER"
if [[ "$CASE" == quiesce-fail && "$1" == -w ]]; then exit 1; fi
if [[ "$CASE" == no-owner && "$1" == -k ]]; then exit 1; fi
if [[ "$CASE" == kill-error && "$1" == -k ]]; then exit 2; fi
if [[ "$CASE" == delayed-hives && "$1" == -k ]]; then
    for hive in system.reg user.reg userdef.reg; do [[ -s "$WINEPREFIX/$hive" ]]; done
fi
''')
        server.chmod(0o700)
        p=subprocess.run(["bash",str(worker),str(install),str(work),str(prefix),str(lane),method],env=env,capture_output=True)
        assert p.returncode==expected,(method,scenario,p.returncode,p.stdout,p.stderr)
        order=(work/"order.txt").read_text().splitlines()
        assert order[0]=="wineboot.exe" and order[-2:]==["server-k","server-w"],(scenario,order)
        if scenario in ("ok","late-pipe","delayed-hives","no-owner"):
            assert order==["wineboot.exe","server-k","server-w","pe32.exe","server-k","server-w","pe64.exe","server-k","server-w"],order
            assert "REGISTRY_READY_BEFORE_QUIESCE" in (lane/"bootstrap-cleanup.log").read_text()
            assert "REGISTRY_READY_AFTER_QUIESCE" in (lane/"bootstrap-cleanup.log").read_text()
        elif scenario=="bad-marker":
            assert order==["wineboot.exe","server-k","server-w","pe32.exe","server-k","server-w"],order
        else: assert len(order)==3,order
        if scenario=="late-pipe":
            assert "LATE_DESCENDANT_DRAINED" in (lane/"bootstrap.log").read_text()
            assert json.loads((lane/"bootstrap.log.status").read_text())["capture_complete"]
        assert (work/"unknown-server-state").exists()==(scenario in ("quiesce-fail","kill-error"))
        assert ("PRIVATE_SERVER_QUIESCED" in (lane/"bootstrap-cleanup.log").read_text())==(scenario not in ("quiesce-fail","kill-error"))
        if scenario=="no-owner":assert '"disposition": "KILL_RC1_POST_QUIESCENT"' in (lane/"bootstrap-cleanup.log").read_text()
        if scenario=="kill-error":assert '"rc": 2' in (lane/"bootstrap-cleanup.log").read_text()
print("SDL_PREP_WORKER_SELFTEST_PASS 5 normal mock paths + 5 negative controls; exact lock and process witness, async drain and passive persistence")
