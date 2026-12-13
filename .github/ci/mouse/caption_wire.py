"""Strict diagnostic classifier. Never infer an up from a leave alone."""
import re
from threading import Thread
from time import monotonic

PATTERN = re.compile(
    r'\b(wl_pointer[@#]\d+\.(?:enter|leave|button|frame|motion)|'
    r'xdg_toplevel[@#]\d+\.(?:move|resize))\(([^)]*)\)')
DRIVER = re.compile(
    r'\b(?:pointer_handle_(?:enter|leave|button)|WAYLAND_SysCommand) '
    r'(?:hwnd|cmd)=[0-9a-fA-Fx=, #\w.\-]+$')


def drain(pipe, path):
    # Never retain arbitrary protocol payloads, env or stdout of unrelated tools.
    length = 0
    with path.open('w') as out:
        for line in pipe:
            text = line.decode(errors='replace').strip()
            found = PATTERN.search(text) or DRIVER.search(text)
            if not found:
                continue
            value = found.group(0)
            if len(value) > 240 or length >= 2500:
                if length == 2500:
                    print('TRUNCATED', file=out, flush=True)
                    length += 1
                continue
            print(int(monotonic()*1000), value, file=out, flush=True)
            length += 1


def begin_trace(proc, logs):
    Thread(target=drain, args=(proc.stderr, logs/'caption-wire.log'), daemon=True).start()


def classify(text):
    if 'TRUNCATED' in text:
        return 'INCOMPLETE'
    events = []
    for match in PATTERN.finditer(text):
        obj, kind = match[1].split('.')
        args = [v.strip() for v in match[2].split(',')]
        events.append((obj, kind, args))
    # Positive control: one normal client click reaches the same device first.
    left = [(i, o, a) for i, (o, k, a) in enumerate(events)
            if k == 'button' and len(a) == 4 and a[2] == '272']
    if len(left) not in (3, 4) or [a[3] for _, _, a in left[:3]] != ['1', '0', '1']:
        return 'NO_CLEAN_CONTROL'
    index, pointer, args = left[2]
    if any(o != pointer for _, o, _ in left):
        return 'MULTIPLE_POINTERS'
    if len(left) == 4 and left[3][2][3] != '0':
        return 'UNEXPECTED_BUTTON'
    moves = [i for i, (_, k, a) in enumerate(events)
             if k == 'move' and a[-1] == args[0] and i > index]
    if len(moves) != 1:
        return 'NO_MATCHING_SERIAL'
    relevant = [(i, k, a) for i, (o, k, a) in enumerate(events)
                if o == pointer and i > moves[0]]
    leaves = [(i, a[1]) for i, k, a in relevant if k == 'leave' and len(a) == 2]
    if len(leaves) != 1:
        return 'NO_UNIQUE_LEAVE'
    leave, surface = leaves[0]
    enters = [i for i, k, a in relevant if k == 'enter' and i > leave and a[1] == surface]
    if len(enters) != 1:
        return 'NO_MATCHING_RETURN'
    enter, = enters
    if len(left) == 4:
        up = left[-1][0]
        return 'UP_WHILE_UNFOCUSED' if leave < up < enter else 'UP_ON_WIRE_OTHER_ORDER'
    after = [k for i, k, _ in relevant if i > enter]
    if after.count('motion') < 2 or not after or after[-1] != 'frame':
        return 'INCOMPLETE'
    return 'NO_UP_ON_OBSERVED_WIRE'
