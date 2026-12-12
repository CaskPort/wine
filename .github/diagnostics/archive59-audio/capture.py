"""Run a finite, synthetic audio loopback in a private hosted-runner Pulse daemon."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess as sp
import tempfile
import time

from oracle import RATE, N, measure, require, stimulus


def halt(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except sp.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


def wait_for(predicate, timeout, what):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        if predicate():
            return
        time.sleep(0.05)
    raise ValueError(what)


def capture(bits, mode, root, work, trace):
    base = Path.cwd()
    wine = root / 'archive59-install'
    driver = wine / 'lib/wine/x86_64-unix/winepulse.so'
    socket = work / 'pulse.sock'
    server = recorder = app = None
    env = dict(os.environ, HOME=str(work), XDG_RUNTIME_DIR=str(work), XDG_CONFIG_HOME=str(work/'cfg'),
               PULSE_SERVER='unix:' + str(socket), WINEPREFIX=str(work/'prefix'),
               WINEDLLOVERRIDES='mscoree,mshtml=', WINEDEBUG='-all',
               WINELOADER=str(wine/'bin/wine'), WINESERVER=str(wine/'bin/wineserver'))
    for name in ('GH_TOKEN', 'GITHUB_TOKEN', 'PULSE_SOURCE', 'PULSE_SINK', 'PULSE_COOKIE',
                 'PULSE_RUNTIME_PATH', 'PULSE_CLIENTCONFIG', 'DBUS_SESSION_BUS_ADDRESS'):
        env.pop(name, None)

    def pactl(kind):
        return json.loads(sp.check_output(['pactl', '-f', 'json', 'list', kind], env=env,
                                         timeout=3, stderr=sp.DEVNULL))

    def stream_witness():
        # Independently tie the sole playing stream to the exact ELF mapped by its client.
        for item in pactl('sink-inputs'):
            if item['sink'] != sink or item.get('corked', True) or item.get('mute', True):
                continue
            pid = item.get('properties', {}).get('application.process.id', '')
            if 'active_stream_observed' not in trace:
                trace.append('active_stream_observed')
            if not re.fullmatch('[1-9][0-9]*', str(pid)):
                continue
            if not bits:
                return int(pid) == app.pid
            try:
                maps = Path(f"/proc/{pid}/maps").read_text()
            except (FileNotFoundError, ProcessLookupError):
                continue
            if 'stream_pid_readable' not in trace:
                trace.append('stream_pid_readable')
            if any(row.endswith(' ' + str(driver.resolve())) for row in maps.splitlines()):
                return True
        return False

    with (work/'debug').open('wb') as logs, (work/'capture.pcm').open('wb') as raw:
        try:
            trace.append("phase=pulse")
            server = sp.Popen(['pulseaudio','--daemonize=no','--exit-idle-time=-1',
                               '--use-pid-file=no','--log-target=stderr', '-n',
                               '-L', f'module-native-protocol-unix socket={socket}',
                               '-L', f'module-null-sink sink_name=gate format=s16le rate={RATE} channels=2'],
                              cwd=work, env=env, stdout=logs, stderr=logs)
            wait_for(socket.is_socket, 8, "isolated server unavailable")
            wait_for(lambda: any(s['name']=='gate' for s in pactl('sinks')), 6, "null sink unavailable")
            sinks = pactl('sinks')
            require(len(sinks)==1 and sinks[0]['name']=='gate', 'unexpected outputs')
            sink = sinks[0]['index']
            sources = pactl('sources')
            require(len(sources)==1 and sources[0]['name']=='gate.monitor', 'unexpected inputs')
            if bits:
                trace.append("phase=prefix")
                sp.run([wine/'bin/wine','reg','add',r'HKCU\Software\Wine\Drivers','/v','Audio',
                        '/d','pulse','/f'], cwd=work, env=env, stdout=logs, stderr=logs, timeout=95, check=True)
                # A fresh GUI prefix can keep explorer/services alive. Read the driver
                # value back; waiting for all processes to exit is a teardown check.
                trace.append('phase=audio-registry')
                key = sp.check_output([wine/'bin/wine','reg','query',r'HKCU\Software\Wine\Drivers',
                                       '/v','Audio'],cwd=work,env=env,stderr=logs,timeout=20)
                require(re.search(rb'(?i)\bAudio\s+REG_SZ\s+pulse\s*$',key), 'audio registry readback')

            # Preserve the original cold arms. In additional arms submit
            # silence as part of the actual input, never crop captured samples.
            signal = stimulus().tobytes()
            trace.append('payload_sha256=' + hashlib.sha256(signal).hexdigest())
            guard = bytes(4 * (RATE // 5))
            if mode in ('prime', 'guard'):
                signal = guard + signal
            if mode == 'guard':
                signal += guard
            frames = len(signal) // 4
            trace.append(f'payload_frames={N} submitted_frames={frames}')
            (work/'stimulus.pcm').write_bytes(signal)
            trace.append('input_sha256=' + hashlib.sha256(signal).hexdigest())
            trace.append('phase=capture')
            recorder = sp.Popen(['parec','--raw','--device=gate.monitor','--format=s16le',
                                 f'--rate={RATE}','--channels=2','--latency-msec=30'],
                                cwd=work, env=env, stdout=raw, stderr=logs)
            wait_for(lambda: os.fstat(raw.fileno()).st_size >= RATE, 8, 'no pre-roll')
            require(not any(not i.get('corked',True) for i in pactl('sink-inputs')), 'nonempty baseline')
            trace.append('phase=play')
            if bits:
                cmd = [wine/'bin/wine',base/f'player{bits}.exe',mode]
            else:
                cmd = ['pacat', '--playback', '--raw', '--device=gate', '--format=s16le',
                       f'--rate={RATE}', '--channels=2', '--latency-msec=30', 'stimulus.pcm']
            app = sp.Popen(cmd, cwd=work, env=env,
                           stdout=sp.PIPE,stderr=logs,text=True)
            witnessed = False
            deadline = time.monotonic() + 22
            while app.poll() is None and time.monotonic() < deadline:
                if not witnessed and stream_witness():
                    trace.append("route=active-stream-on-gate+" + ("sealed-winepulse.so" if bits else "native-pacat"))
                    witnessed=True
                time.sleep(0.075)
            trace.append('phase=player-exit')
            out = app.communicate(timeout=2)[0].strip()
            trace.append(f"player_exit={app.returncode}")
            require(app.returncode == 0, 'waveOut failed')
            if bits:
                play = re.fullmatch(rf"PLAYED PE{bits} frames={frames} ms=(\d+) mode={mode}", out)
                require(play and 2500 <= int(play[1]) - (frames-N)//48 <= 5000, 'play clock mismatch')
                trace.append(out)
            require(witnessed,'sink route unproven')
            written = os.fstat(raw.fileno()).st_size
            wait_for(lambda: os.fstat(raw.fileno()).st_size >= written + 2*RATE, 5, 'no post-roll')
            require(server.poll() is None and recorder.poll() is None, 'capture path exited')
            halt(recorder)
            data = (work/'capture.pcm').read_bytes()
            trace.append('capture_sha256=' + hashlib.sha256(data).hexdigest())
            trace.append("phase=compare")
            trace.append(measure(data, trace))
        finally:
            halt(app)
            halt(recorder)
            if (work/'prefix').exists():
                try:
                    sp.run([wine/'bin/wineserver','-k'],env=env,timeout=5,stdout=logs,stderr=logs)
                except sp.TimeoutExpired:
                    pass
            halt(server)


def main():
    require(os.environ.get('RUNNER_ENVIRONMENT')=='github-hosted' and
            os.environ.get('GITHUB_REPOSITORY')=='CaskPort/wine', 'runner scope')
    root = Path(os.environ['RUNNER_TEMP'])
    ok = True
    trials = [(0,'native'), (0,'guard')]
    trials.extend((bits,mode) for bits in (64,32) for mode in ('close','hold','prime','guard'))
    for bits, mode in trials:
        lane = f'PE{bits}_WAVEOUT_{mode.upper()}' if bits else 'PULSE_'+mode.upper()
        trace = ['lane=' + lane]
        try:
            with tempfile.TemporaryDirectory(dir=root, prefix=f'archive59-pe{bits}.') as directory:
                capture(bits, mode, root, Path(directory), trace)
            verdict = f'{lane}_STEREO_MATCH'
        except Exception as exc:
            ok = False
            # Only controlled numeric output and local failure names, never captured bytes.
            msg = str(exc) if type(exc) is ValueError else type(exc).__name__
            if isinstance(exc, sp.CalledProcessError):
                trace.append(f'child_exit={exc.returncode}')
            if isinstance(exc, sp.TimeoutExpired):
                trace.append(f'timeout_seconds={exc.timeout}')
            trace.append('reason=' + msg[:240].replace('\n',' '))
            verdict = f'{lane}_NOT_VERIFIED'
        text = '\n'.join(trace+[verdict]) + '\n'
        print(text, flush=True)
        (root/'archive59-evidence'/f'pe{bits}-{mode}-audio.log').write_text(text)
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as summary:
            print(verdict, file=summary)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
