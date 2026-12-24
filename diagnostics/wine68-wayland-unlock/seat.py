"""One persistent virtual device in the freshly created, headless CI compositor."""

import socket
import struct
import time


def words(*args):
    return struct.pack(f"={len(args)}I", *(a & 0xffffffff for a in args))


class Pointer:
    # wlr-protocols/unstable/wlr-virtual-pointer-unstable-v1.xml version 1.
    # Object IDs: display 1, registry 2, sync 3, manager 4, pointer 5.
    def __init__(self, path, width, height):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(3)
        self.sock.connect(path)
        self.extent = (width, height)
        self.request(1, 1, words(2))
        self.request(1, 0, words(3))
        manager = None
        xdg_version = 0
        while True:
            obj, header = struct.unpack("=II", self.read(8))
            size, opcode = header >> 16, header & 65535
            if size < 8 or size % 4:
                raise ValueError("bad Wayland header")
            data = self.read(size - 8)
            if obj == 1 and opcode == 0:
                raise RuntimeError(data)
            if obj == 3:
                break
            if obj == 2 and opcode == 0:
                name, n = struct.unpack_from("=II", data)
                interface = data[8:8+n]
                if interface == b"xdg_wm_base\0":
                    xdg_version, = struct.unpack_from("=I", data, 8 + ((n + 3) & ~3))
                if interface == b"zwlr_virtual_pointer_manager_v1\0":
                    manager = words(name, n) + interface.ljust((n + 3) & ~3, b"\0")
        # Overlay ge-wine-wayland/0031 needs v3. Stock accepts v2, so gate the pair.
        print("registry xdg_wm_base", xdg_version, flush=True)
        if xdg_version < 3:
            raise RuntimeError("NOT_RUN: comparison requires xdg_wm_base >= 3")
        if not manager:
            raise RuntimeError("missing wlr virtual pointer protocol")
        self.request(2, 0, manager + words(1, 4))
        self.request(4, 0, words(0, 5))  # default seat in single-seat Sway
        self.held = set()

    def read(self, n):
        out = b""
        while len(out) < n:
            part = self.sock.recv(n - len(out))
            if not part:
                raise ConnectionError("Wayland socket closed")
            out += part
        return out

    def request(self, obj, opcode, data=b""):
        self.sock.sendall(words(obj, ((8 + len(data)) << 16) | opcode) + data)

    def frame(self, opcode, *args):
        stamp = time.monotonic_ns() // 1000000
        print("host", stamp, opcode, *args, flush=True)
        self.request(5, opcode, words(stamp, *args))
        self.request(5, 4)
        return stamp

    def move(self, x, y):
        if not (0 <= x < self.extent[0] and 0 <= y < self.extent[1]):
            raise ValueError((x, y))
        return self.frame(1, x, y, *self.extent)

    def button(self, key, down):
        if down == (key in self.held):
            raise ValueError("unbalanced host button")
        self.frame(2, 0x110 + "LRMXY".index(key), int(down))
        (self.held.add if down else self.held.remove)(key)

    def scroll(self, axis, direction):
        self.request(5, 5, words(0))  # wheel
        self.frame(7, axis, direction * 15 * 256, direction)

