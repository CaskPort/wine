import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from matrix import Event
from startup import drain, evidence, events, trace_state


def event(name, value=0):
    return Event(name, 100, 0, 0, 0, 0, value, 0)


class Startup(unittest.TestCase):
    def setUp(self):
        self.rows = [event('ready', 32), event('pump'), event('timer')]
        self.rows += [event('tick')] * 25
        self.samples = [(i/10, (1, 432), i+1) for i in range(25)]

    def stage(self, rows, samples, status):
        r = evidence(rows, samples, status)
        self.assertEqual(r['matrix'], 'NOT_RUN')
        return r['stage']

    def test_real_failure_shape(self):
        self.assertEqual(self.stage(self.rows[:1], [], 0), 'NO_TICK_WITNESS')
        self.assertEqual(self.stage([], [], 0), 'NO_PE32_READY')

    def test_pump(self):
        for tag in ('quit', 'destroy', 'close', 'return'):
            self.assertEqual(self.stage(self.rows+[event(tag)], self.samples, 0),
                             'CLOSE_OR_QUIT')
        self.assertEqual(self.stage(self.rows+[event('pump_error', 6)], self.samples, 5),
                         'GETMESSAGE_ERROR')

    def test_launcher(self):
        self.assertEqual(self.stage(self.rows, self.samples, None), 'WINDOW_LIVE')
        self.assertEqual(self.stage(self.rows, self.samples, 0), 'WINDOW_AFTER_LAUNCHER_EXIT')
        self.assertEqual(self.stage(self.rows, [], None), 'NO_XDG_WINDOW')

    def test_stale_or_missing(self):
        for bad in [self.samples[:4], self.samples[:8] + self.samples[18:],
                    [(t, key, min(count, 12)) for t, key, count in self.samples],
                    [(t, (count, 1), count) for t, _, count in self.samples]]:
            self.assertEqual(self.stage(self.rows, bad, None), 'NO_SUSTAINED_WINDOW')

    def trace(self, body, rc=0xffffffff, error=2, timer=True):
        start = b'other boot data\nM12_ARM 015c\r\n'
        if timer:
            start += (b'015c: set_win_timer( win=00000008, msg=00000113, rate=00000032, id=1 )\n'
                      b'015c: set_win_timer() = 0 { id=1 }\n')
        data = start + b'M12_FIRST 015c\n' + body + b'M12_END 015c\n'
        with TemporaryDirectory() as d:
            p = Path(d) / 'tail'
            drain(io.BytesIO(data), p)
            rows = [event('pump', 348), event('first_result', error)._replace(mask=rc)]
            return trace_state(p, rows), p.read_text()

    def test_status(self):
        body = (b'015c: get_message( flags=04ff0001, get_win=00000000, internal=00000000 )\n'
                b'0114: get_message() = PENDING { data=OTHER }\n'
                b'015c: get_message() = OBJECT_NAME_NOT_FOUND { msg=00000000, data=SECRET }\n')
        state, lines = self.trace(body)
        self.assertTrue(state['scoped_trace'] and state['balanced'])
        self.assertEqual(state['replies'], ['OBJECT_NAME_NOT_FOUND'])
        self.assertEqual(state['first_status'], 'ffffffff')
        self.assertEqual(state['first_error'], '00000002')
        for token in ('OTHER', 'SECRET', 'PENDING', 'boot'):
            self.assertNotIn(token, lines)

    def test_fault(self):
        body = (b'015c:trace:seh:handle_syscall_fault code=c0000005 flags=0 addr=ffff\n'
                b'015c:trace:seh:handle_syscall_fault returning to user mode ip=abcd ret=c0000005\n')
        state, lines = self.trace(body, 0xc0000005, 0x5a17d00d)
        self.assertTrue(state['scoped_trace'] and state['sentinel_unchanged'])
        self.assertEqual(state['first_status'], 'c0000005')
        self.assertEqual(len(state['fault_records']), 2)
        self.assertNotIn('abcd', lines)

    def test_incomplete(self):
        msg = b'015c: get_message( flags=00000001 )\n'
        self.assertFalse(self.trace(msg, timer=False)[0]['scoped_trace'])
        self.assertFalse(self.trace(msg)[0]['balanced'])
        state, lines = self.trace(msg*200)
        self.assertFalse(state['scoped_trace'])
        self.assertIn('TRUNCATED', lines)
        self.assertLessEqual(len(lines.splitlines()), 100)

    def test_partial(self):
        with TemporaryDirectory() as d:
            p = Path(d)/'rows'
            p.write_bytes(b'ready 143182 0 0 4 4 32 0\r\npart')
            self.assertEqual(events(p)[0].value, 32)
            self.assertEqual(len(events(p)), 1)
