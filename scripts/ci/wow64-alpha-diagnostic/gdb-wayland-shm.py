#!/usr/bin/env python3
"""#47: bounded SHM counts for the one hosted synthetic framed-GDI fixture."""

import os
import re
import struct
from pathlib import Path

BYTE_CAP = 1024 * 1024
COUNTS_CAP = 8
COLORS = (0xFF00FF, 0x00FFFF, 0x00FF00)


def sample(data, width, height, format_id):
    size = width * height * 4
    if not (300 <= width <= 512 and 100 <= height <= 512 and
            format_id in (0, 1) and 0 < size <= BYTE_CAP and len(data) == size):
        raise ValueError("unverified buffer layout")
    colors = [0, 0, 0]
    opaque = [0, 0, 0]
    alpha_zero = 0
    for (pixel,) in struct.iter_unpack("<I", data):
        rgb = pixel & 0xFFFFFF
        alpha = pixel >> 24
        if format_id == 0 and alpha == 0:
            alpha_zero += 1
        if rgb in COLORS:
            i = COLORS.index(rgb)
            colors[i] += 1
            if format_id == 0 and alpha == 255:
                opaque[i] += 1
    return colors, opaque if format_id == 0 else None, alpha_zero if format_id == 0 else None


def install_probe():
    import gdb

    module = os.path.realpath(os.environ["CASK_PROBE_MODULE"])
    handshake = Path(os.environ["CASK_SHM_PROBE_HANDSHAKE"])
    inferior = gdb.selected_inferior()
    state = {"configured": False, "samples": 0, "pid": None}

    def emit(message):
        gdb.write(message + "\n")
        gdb.flush()

    def in_module(pc):
        name = gdb.solib_name(pc)
        return bool(name and os.path.realpath(name) == module)

    class FixtureAttach(gdb.Breakpoint):
        def __init__(self, address):
            self.address = address
            super().__init__("*" + hex(address), internal=True)
            self.silent = True

        def stop(self):
            if state["samples"] >= COUNTS_CAP:
                return False
            try:
                frame = gdb.newest_frame()
                caller = frame.older()
                active = gdb.selected_inferior()
                if (not caller or caller.name() != "set_window_surface_contents" or
                        frame.pc() != self.address or not in_module(frame.pc()) or
                        not in_module(caller.pc()) or active.num != inferior.num or
                        active.pid <= 0 or active.pid != state["pid"]):
                    return False
                with handshake.open(encoding="ascii") as stream:
                    marker = stream.read(33)
                if not re.fullmatch(r"CASK_FRAMED (?:0x)?[0-9A-Fa-f]{1,8}\n", marker):
                    return False
                hwnd = int(marker.split()[1], 16)
                if not hwnd:
                    return False
                surface = gdb.parse_and_eval("$rdi").cast(
                    gdb.lookup_type("struct wayland_surface").pointer()
                ).dereference()
                # No pixel access until this exact hidden-then-shown fixture HWND matches.
                if int(surface["hwnd"]) != hwnd:
                    return False
                buffer = gdb.parse_and_eval("$rsi").cast(
                    gdb.lookup_type("struct wayland_shm_buffer").pointer()
                ).dereference()
                width, height, fmt, size = (
                    int(buffer[field]) for field in ("width", "height", "format", "map_size")
                )
                if not (300 <= width <= 512 and 100 <= height <= 512 and
                        fmt in (0, 1) and 0 < size == width * height * 4 <= BYTE_CAP
                        and int(buffer["map_data"]) != 0):
                    return False
                rgb, opaque, alpha_zero = sample(
                    active.read_memory(buffer["map_data"], size).tobytes(), width, height, fmt
                )
            except (gdb.error, OSError, RuntimeError, ValueError, TypeError, AttributeError):
                return False
            state["samples"] += 1
            opacity = ",".join(map(str, opaque)) if opaque is not None else "NA"
            zero = str(alpha_zero) if alpha_zero is not None else "NA"
            emit(
                f"SHM_PROBE_COUNTS sample={state['samples']} width={width} height={height} "
                f"format={fmt} rgb={','.join(map(str, rgb))} opaque={opacity} zero_alpha={zero}"
            )
            return False

    def add_on_driver(event):
        if state["configured"] or os.path.realpath(event.new_objfile.filename) != module:
            return
        try:
            gdb.lookup_type("struct wayland_surface")
            gdb.lookup_type("struct wayland_shm_buffer")
            symbol = (gdb.lookup_global_symbol("wayland_surface_attach_shm")
                      or gdb.lookup_static_symbol("wayland_surface_attach_shm"))
            if not symbol or symbol.symtab.objfile.filename != module:
                return
            address = int(symbol.value().address)
            state["pid"] = gdb.selected_inferior().pid
            if not in_module(address) or state["pid"] <= 0:
                return
            # Instruction address at exact entry preserves x86-64 SysV RDI/RSI;
            # a source breakpoint may be moved past the native prologue.
            state["breakpoint"] = FixtureAttach(address)
            state["configured"] = True
            emit("SHM_PROBE_ATTACHED mode=fixture-local")
        except (gdb.error, RuntimeError, TypeError, ValueError, AttributeError):
            return

    gdb.events.new_objfile.connect(add_on_driver)
