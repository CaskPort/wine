"""Single-PE32 startup only. No matrix, clicks, other desktop or inferred passes."""
import re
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
    # One shared stderr pipe; discard bootstrap and never retain request data.
    # The set_win_timer reply proves whether wineserver tracing reached us.
    owner = None
    phase = 'off'
    count = 0
    cut = False
    with path.open('w') as out:
        while (raw := stream.readline(16384)):
            if phase == 'done':
                continue
            if owner is None and b'M12_ARM ' not in raw:
                continue
            line = raw.decode('ascii', errors='replace').strip()
            marker = re.fullmatch(r'M12_(ARM|FIRST|END) ([0-9a-fA-F]{4,8})', line)
            if marker:
                tid = int(marker[2], 16)
                if owner is None and marker[1] == 'ARM':
                    owner = tid
                if tid != owner:
                    continue
                phase = {'ARM': 'timer', 'FIRST': 'first', 'END': 'done'}[marker[1]]
                print(phase, f'{owner:04x}', file=out, flush=True)
                continue
            if owner is None or cut:
                continue
            prefix = re.match(r'([0-9a-fA-F]{4,8}):', line)
            if not prefix or int(prefix[1], 16) != owner:
                continue
            line = line[prefix.end():].lstrip()
            reply = re.match(r'(get_message|set_win_timer)\(\) = ([A-Z_0-9a-f]{1,56})\b', line)
            request = re.match(r'(get_message|set_win_timer)\( ', line)
            fault = re.match(r'trace:seh:handle_syscall_fault (?:code=|returning to user mode '
                             r'ip=[0-9a-fA-F]+ ret=)([0-9a-fA-F]{1,8})\b', line)
            msg = re.match(r'trace:msg:peek_message got type (\d+) msg ([0-9a-fA-F]+) ', line)
            if reply:
                fields = [reply[1], 'reply', reply[2]]
                for name in ('msg', 'type', 'total'):
                    val = re.search(r'\b' + name + r'=([0-9a-fA-F]{1,10})\b', line)
                    if val:
                        fields.append(name+'='+val[1])
            elif request:
                fields = [request[1], 'request']
                for name in ('flags', 'get_win', 'get_first', 'get_last', 'internal', 'rate'):
                    val = re.search(r'\b' + name + r'=([0-9a-fA-F]{1,8})\b', line)
                    if val:
                        fields.append(name+'='+val[1])
            elif fault:
                fields = ['syscall_return' if 'ret=' in line else 'syscall_fault', fault[1]]
            elif msg:
                fields = ['peek', msg[1], msg[2]]
            else:
                continue
            print(phase, *fields, file=out, flush=True)
            count += 1
            if count >= 96:
                print('TRUNCATED', file=out, flush=True)
                cut = True


def trace_state(path, rows):
    lines = path.read_text().splitlines() if path.exists() else []
    owner = next((e.value for e in rows if e.name == 'pump'), None)
    raw = next((e for e in rows if e.name == 'first_result'), None)
    state = {'scoped_trace': False}
    if raw is not None:
        state.update(first_status=f'{raw.mask:08x}', first_error=f'{raw.value & 0xffffffff:08x}',
                     sentinel_unchanged=raw.value == 0x5a17d00d)
    if not owner or not raw or 'TRUNCATED' in lines:
        return state
    key = f'{owner:04x}'
    controls = ['timer '+key, 'timer set_win_timer request rate=00000032',
                'timer set_win_timer reply 0', 'first '+key, 'done '+key]
    positions = [lines.index(s) for s in controls if lines.count(s) == 1]
    if len(positions) != len(controls) or positions != sorted(positions):
        return state
    data = lines[positions[-2]+1:positions[-1]]
    requests = [s for s in data if s.startswith('first get_message request')]
    replies = [s.split()[3] for s in data if s.startswith('first get_message reply ')]
    state.update(scoped_trace=True, get_message_requests=len(requests), replies=replies,
                 balanced=len(requests) == len(replies),
                 fault_records=[s for s in data if s.startswith('first syscall_')])
    return state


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
    env = dict(os.environ, WINEDEBUG='trace+server,trace+msg,trace+seh')
    with trace.open('wb') as stdout:
        proc = sp.Popen([env['WINELOADER'], str(work / 'observer.exe')],
                        env=env, stdout=stdout, stderr=sp.PIPE)
    Thread(target=drain, args=(proc.stderr, logs/'pump.log'), daemon=True).start()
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
    rows = events(trace)
    result = evidence(rows, samples, proc.poll())
    result.update(trace_state(logs/'pump.log', rows))
    result['launcher_exit_s'] = None if exited is None else round(exited-start, 3)
    (logs/'samples.json').write_text(json.dumps(samples))
    (logs/'startup.json').write_text(json.dumps(result, indent=2))
    print(result)
    # Only a live launcher AND a live PE32 window qualify for this startup check.
    return int(result['stage'] != 'WINDOW_LIVE' or not result['scoped_trace'])


if __name__ == '__main__':
    check(os.environ.get('RUNNER_ENVIRONMENT') == 'github-hosted'
          and os.environ.get('GITHUB_ACTIONS') == 'true' and sys.argv[3] == '32',
          'GitHub-hosted PE32 only')
    sys.exit(run(Path(sys.argv[1]), Path(sys.argv[2])))
