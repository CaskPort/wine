import io
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from matrix import Event
from startup import drain, evidence, events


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

    def test_bounded(self):
        with TemporaryDirectory() as d:
            p = Path(d) / 'tail'
            drain(io.BytesIO(b'other trace\n' + b'err:msg:fixture\n' * 500), p)
            self.assertEqual(p.read_text().splitlines(), ['err:msg:fixture'] * 128)
            p.write_bytes(b'ready 143182 0 0 4 4 32 0\r\npart')
            self.assertEqual(events(p)[0].value, 32)
            self.assertEqual(len(events(p)), 1)
