"""Single-PE32 startup only. No matrix, clicks, other desktop or inferred passes."""
import collections
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from threading import Thread
from time import monotonic, sleep

from matrix import Event, check, find, ipc
from seat import Pointer


def events(path):
    with path.open('rb') as stream:
        data = stream.read(256 * 1024 + 1)
    check(len(data) <= 256 * 1024, 'observer trace overflow')
    rows = []
    for line in data.splitlines(keepends=True):
        if line.endswith(b'\n'):
            name, *args = line.decode().split()
            rows.append(Event(name, *map(int, args)))
    return rows


def evidence(rows, samples, exit_code):
    names = [e.name for e in rows]
    result = {'launcher_exit': exit_code, 'messages': names[:24],
              'ticks': names.count('tick'), 'matrix': 'NOT_RUN'}
    if 'pump_error' in names:
        stage = 'GETMESSAGE_ERROR'
    elif any(n in names for n in ('quit', 'close', 'destroy', 'return')):
        stage = 'CLOSE_OR_QUIT'
    elif [e.value for e in rows if e.name == 'ready'] != [32]:
        stage = 'NO_PE32_READY'
    elif 'pump' not in names or 'timer' not in names or not result['ticks']:
        stage = 'NO_TICK_WITNESS'
    elif not samples or not samples[-1][1]:
        stage = 'NO_XDG_WINDOW'
    else:
        # Three or more fresh tick observations on the same continuously sampled
        # xdg_toplevel spanning >= 2 seconds, including a recent final sample.
        end, ident, ticks = samples[-1]
        kept = []
        for t, key, count in reversed(samples):
            if key != ident or not count or (kept and kept[-1][0] - t > .5):
                break
            kept.append((t, count))
        held = (kept and end - kept[-1][0] >= 2 and ticks >= kept[-1][1] + 2
                and any(t >= end - .5 and n < ticks for t, n in kept))
        if held:
            stage = 'WINDOW_LIVE' if exit_code is None else 'WINDOW_AFTER_LAUNCHER_EXIT'
        else:
            stage = 'NO_SUSTAINED_WINDOW'
    result['stage'] = stage
    return result


def drain(stream, path):
    # Retain a small, whitelisted diagnostic tail, never command lines or env.
    tail = collections.deque(maxlen=128)
    with path.open('w') as out:
        for raw in stream:
            line = raw.decode(errors='replace')
            if any(k in line for k in ('NtTerminateProcess ', 'dispatch_exception ',
                                       'Unhandled exception', 'err:waylanddrv:',
                                       'err:winediag:', 'err:seh:', 'err:msg:')):
                tail.append(line[:400].rstrip())
                out.seek(0)
                out.write('\n'.join(tail) + '\n')
                out.truncate()
                out.flush()


def run(work, logs):
    outs = ipc('outputs')
    check(len(outs) == 1 and outs[0]['name'].startswith('HEADLESS-'), 'not headless')
    r = outs[0]['rect']
    check(not r['x'] and not r['y'] and outs[0]['scale'] == 1, 'wrong geometry')
    path = work / os.environ['WAYLAND_DISPLAY']
    check(path.parent == work and path.is_socket(), 'not private')
    device = Pointer(str(path), r['width'], r['height'])
    device.move(10, 10)  # original out-of-window baseline only
    sleep(.3)
    check(any(d['type'] == 'pointer' for d in ipc('inputs')), 'no pointer')
    trace = logs / 'observer.log'
    env = dict(os.environ, WINEDEBUG='warn+waylanddrv,trace+process,trace+seh')
    with trace.open('wb') as stdout:
        proc = sp.Popen([env['WINELOADER'], str(work / 'observer.exe')],
                        env=env, stdout=stdout, stderr=sp.PIPE)
    Thread(target=drain, args=(proc.stderr, logs/'wine-tail.log'), daemon=True).start()
    start = monotonic()
    deadline = start + 90
    samples = []
    first = None
    exited = None
    while monotonic() < deadline:
        views = list(find(ipc('tree')))
        v = views[0] if len(views) == 1 else None
        ident = (v['id'], v.get('pid')) if v and v.get('visible') and all(
            v['rect'][k] > 0 for k in ('width', 'height')) else None
        rows = events(trace)
        now = monotonic()
        rc = proc.poll()
        if rc is not None and exited is None:
            exited = now
            print('launcher-exit', round(now-start, 3), rc)
        if first is None and (rows or exited is not None):
            first = now
        ticks = sum(e.name == 'tick' for e in rows)
        if not samples or ident != samples[-1][1]:
            print('xdg', round(now-start, 3), ident, 'ticks', ticks)
        samples.append((now-start, ident, ticks))
        if first is not None and now - (exited or first) >= 4:
            break
        sleep(.12)
    result = evidence(events(trace), samples, proc.poll())
    result['launcher_exit_s'] = None if exited is None else round(exited-start, 3)
    (logs/'samples.json').write_text(json.dumps(samples))
    (logs/'startup.json').write_text(json.dumps(result, indent=2))
    print(result)
    # Only a live launcher AND a live PE32 window qualify for this startup check.
    return int(result['stage'] != 'WINDOW_LIVE')


if __name__ == '__main__':
    check(os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
          and os.environ.get('GITHUB_ACTIONS') == 'true' and sys.argv[3] == '32',
          'GitHub-hosted PE32 only')
    sys.exit(run(Path(sys.argv[1]), Path(sys.argv[2])))
