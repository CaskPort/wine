"""Source-only checks. No device, Wine, binary build or display server required."""
from pathlib import Path
import unittest

from matrix import Event, buttons, dropped, geometry, idle, coordinate_sample
from seat import Pointer, words


def row(name, bits=0, x=355, y=170, value=0, capture=0):
    return Event(name, 42, bits, bits, x, y, value, capture)


class Checks(unittest.TestCase):
    def test_coordinates(self):
        stamp=124364
        wire=("wl_pointer#24.motion(124364, 258.00000000, 95.00000000)\n"
              "zwp_relative_pointer_v1#25.relative_motion(0, 124364000, 110.00000000, 0.00000000, 110.00000000, 0.00000000)\n")
        rows=[row("move",x=254,y=65),row("cursor",x=254,y=65),row("raw",x=110,y=0)]
        args=(wire,stamp,(258,95),(144,65),(254,65))
        self.assertEqual(coordinate_sample(rows,*args)["delta"],(110,0))
        for bad in (rows[:2],rows+[rows[2]],[rows[0]._replace(x=364),*rows[1:]],
                    [rows[0],rows[1]._replace(x=364),rows[2]],
                    [*rows[:2],rows[2]._replace(mask=1)],
                    [*rows[:2],rows[2]._replace(x=0)]):
            self.assertRaises(AssertionError,coordinate_sample,bad,*args)
        self.assertRaises(AssertionError,coordinate_sample,rows,"",*args[1:])
        self.assertRaises(AssertionError,coordinate_sample,rows,wire+wire,*args[1:])
        self.assertRaises(AssertionError,coordinate_sample,rows,wire.replace("258.00000000","368.00000000"),*args[1:])

    def test_clicks(self):
        pair = [row("Ld", 1), row("Lu")]
        buttons(pair, "Ld Lu")
        buttons(pair + [row("L2", 1), row("Lu")], "Ld Lu L2 Lu")
        self.assertRaises(AssertionError, buttons, pair + pair, "Ld Lu L2 Lu")
        self.assertRaises(AssertionError, buttons, pair + [row("Lu")], "Ld Lu")
        self.assertRaises(AssertionError, buttons, [row("Ld", 1), row("Lu", 1)], "Ld Lu")
        self.assertRaises(AssertionError, buttons, pair[:1], "Ld Lu")

    def test_idle(self):
        idle([row("move"), row("tick")])
        for bad in [row("move", 1), row("move")._replace(mask=1), row("move", capture=1),
                    row("move")._replace(keys=1), row("exit")]:
            self.assertRaises(AssertionError, idle, [bad, row("tick")])

    def test_geometry(self):
        r = (100, 100, 450, 320)
        moved = (150, 150, 450, 320)
        resized = (100, 100, 500, 370)
        geometry(r, moved, [moved]*4, False)
        geometry(r, resized, [resized]*4, True)
        self.assertRaises(AssertionError, geometry, r, moved, [moved, r, moved], False)
        self.assertRaises(AssertionError, geometry, r, moved, [moved], True)
        self.assertRaises(AssertionError, geometry, r, r, [r], False)

    def test_ole(self):
        success = row("end", 1, value=0x40100)
        copy = row("payload", value=1)
        reject = row("end", value=0x40100)
        dropped([copy, success], True)
        dropped([row("leave"), reject], False)
        for bad in [[success], [copy, copy, success], [copy._replace(x=99), success],
                    [row("bad_payload"), success], [copy, reject]]:
            self.assertRaises(AssertionError, dropped, bad, True)
        self.assertRaises(AssertionError, dropped, [copy, row("leave"), reject], False)

    def test_wire(self):
        class Fake:
            stream = words(2, 52 << 16, 17, 32) + b"zwlr_virtual_pointer_manager_v1\0" + words(2)
            sync = words(3, 12 << 16, 123)
            xdg = words(2, 32 << 16, 18, 12) + b"xdg_wm_base\0"
            stream += xdg + words(5) + sync
            sent = []

            def connect(self, path):
                pass

            def settimeout(self, _):
                pass

            def recv(self, n):
                data, self.stream = self.stream[:min(n, 3)], self.stream[min(n, 3):]
                return data

            def sendall(self, data):
                self.sent.append(data)

        from unittest.mock import patch
        with patch("seat.socket.socket", return_value=Fake()):
            p = Pointer("unused", 1280, 800)
            p.move(25, 25)
            p.button("R", True)
            p.button("R", False)
            self.assertRaises(ValueError, p.button, "R", False)
            self.assertRaises(ValueError, p.move, -1, 1)
            self.assertEqual(Fake.sent[-2][12:], words(273, 0))
            self.assertEqual(Fake.sent[-1], words(5, (8 << 16) | 4))
            self.assertEqual(Fake.sent[3], words(4, 16 << 16, 0, 5))

        for version in (0, 2, 3):
            device = Fake()
            device.sent = []
            device.stream = Fake.stream[:52]
            if version:
                device.stream += Fake.xdg + words(version)
            device.stream += Fake.sync
            with patch("seat.socket.socket", return_value=device):
                if version < 3:
                    with self.assertRaisesRegex(RuntimeError, "NOT_RUN"):
                        Pointer("unused", 1280, 800)
                    self.assertEqual(len(device.sent), 2)  # registry + sync only
                else:
                    Pointer("unused", 1280, 800)
                    self.assertEqual(len(device.sent), 4)

    def test_fixture(self):
        cpp = Path(__file__).with_name("observer.cpp").read_text()
        for name in ["DoDragDrop(", "RegisterDragDrop(", "GetAsyncKeyState(", "CS_DBLCLKS"]:
            self.assertIn(name, cpp)
        for name in ["SendInput(", "SetCursorPos(", "mouse_event(", "PostMessage("]:
            self.assertNotIn(name, cpp)


if __name__ == "__main__":
    unittest.main()

