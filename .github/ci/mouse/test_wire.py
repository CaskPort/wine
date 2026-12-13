import io
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from caption_wire import classify, drain

BASE = '''wl_pointer#8.button(3, 1, 272, 1)
wl_pointer#8.button(4, 2, 272, 0)
wl_pointer#8.button(5, 3, 272, 1)
xdg_toplevel#17.move(wl_seat#5, 5)
wl_pointer#8.leave(6, wl_surface#9)
wl_pointer#8.enter(7, wl_surface#9, 0, 0)
wl_pointer#8.motion(33, 10, 25)
wl_pointer#8.motion(35, 25, 25)
wl_pointer#8.frame()
'''


class Wire(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(classify(BASE), 'NO_UP_ON_OBSERVED_WIRE')
        self.assertEqual(classify(BASE.replace('#', '@')), 'NO_UP_ON_OBSERVED_WIRE')
        self.assertEqual(classify(BASE.replace('seat#5, 5', 'seat#5, 8')), 'NO_MATCHING_SERIAL')
        up = 'wl_pointer#8.button(9, 4, 272, 0)\n'
        self.assertEqual(classify(BASE.replace('wl_pointer#8.enter', up+'wl_pointer#8.enter')),
                         'UP_WHILE_UNFOCUSED')
        self.assertEqual(classify(BASE+up), 'UP_ON_WIRE_OTHER_ORDER')
        self.assertEqual(classify(BASE+'TRUNCATED'), 'INCOMPLETE')
        self.assertEqual(classify(BASE.split('wl_pointer#8.frame')[0]), 'INCOMPLETE')

    def test_filter(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/'wire'
            drain(io.BytesIO(('other data\n' + BASE).encode()), p)
            self.assertNotIn('other data', p.read_text())
            self.assertEqual(classify(p.read_text()), 'NO_UP_ON_OBSERVED_WIRE')
