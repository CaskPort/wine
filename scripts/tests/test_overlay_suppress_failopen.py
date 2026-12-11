"""Signal-and-abandon smoke for issue #22 overlay input suppression.

Two layers (both run without a Wine build or real hardware):

A. Patch-text pins: the actual *.patch files must implement owner-liveness
   (open-only probe, no cached handle) and the fail-open safety valve on
   every suppress entry. If someone reintroduces a cached
   CreateEvent handle, these fail.

B. Policy model: a branch-for-branch Python port of the win32u
   steam_overlay_suppresses_hardware_input logic (see mapping comments)
   running the three acceptance scenarios against a fake named-object
   namespace where owner death destroys the object:
     1. overlay normal open -> close
     2. key pressed while signaled, released after clear (release reaches)
     3. signal, then owner crash -> physical input recovers
   plus the fail-open timer (stuck signaled past the threshold passes
   through). Injected input must pass in ALL scenarios; a scenario that
   only passes injected input is a failure (issue #22 explicit condition).

CI constraint: no Wine build, no compositor, no hardware here, so the
model pins the policy logic while part A pins the real patch text to the
same policy. Real-hardware symmetry stays delegated (see PR body).
"""
import os
from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[2]
P07 = REPO / "patches/ge-em-fixups/0007-win32u-suppress-game-input-while-Steam-overlay-is-active.patch"
PVDEV = REPO / "patches/valve-device-input/0001-valve-device-input.patch"
PWSI = REPO / "patches/valve-graphics-wsi/0001-valve-graphics-wsi.patch"

EVENT = "__wine_steamclient_GameOverlayActivated"
FAIL_OPEN_ENV = "WINE_STEAM_OVERLAY_MAX_SUPPRESS_MS"

# --------------------------------------------------------------------------
# A. Patch-text pins


class PatchTextPins(unittest.TestCase):
    def test_win32u_main_path_owner_liveness(self):
        text = P07.read_text()
        # main path probes with open-only NtOpenEvent every check ...
        self.assertIn("NtOpenEvent( &event, SYNCHRONIZE", text)
        # ... and closes the probe handle immediately (no caching).
        self.assertIn("NtClose( event );", text)
        # no persistent handle that could pin a stale signaled object.
        self.assertNotIn("NtCreateEvent( &steam_overlay_event", text)
        self.assertNotIn("static HANDLE steam_overlay_event", text)
        self.assertIn("pthread_once( &steam_overlay_gate_once", text)

    def test_win32u_fail_open_valve(self):
        text = P07.read_text()
        self.assertIn(FAIL_OPEN_ENV, text)
        self.assertIn("steam_overlay_max_suppress_ms", text)
        # open failure (owner gone) passes input through.
        self.assertIn("no owner, no suppress: fail open", text)

    def test_valve_device_input_no_persistent_handles(self):
        text = PVDEV.read_text()
        # the old pin-the-object pattern must be gone everywhere ...
        self.assertNotIn(
            'CreateEventA(NULL, TRUE, FALSE, "__wine_steamclient_GameOverlayActivated")',
            text,
        )
        self.assertNotIn("WaitForSingleObject(steam_overlay_event", text)
        self.assertNotIn("steam_overlay_event;", text)
        # ... replaced by open-only probes on every entry ...
        self.assertIn("steam_overlay_is_active", text)
        self.assertIn(
            'OpenEventA( SYNCHRONIZE, FALSE, "__wine_steamclient_GameOverlayActivated" )',
            text,
        )
        # ... that fail open when the owner is gone.
        self.assertIn("no owner: fail open", text)

    def test_valve_device_input_all_entries_probed(self):
        text = PVDEV.read_text()
        # dinput joystick, xinput set-state + get-state, hidclass device queue.
        self.assertIn("if (steam_overlay_is_active()) /* steam overlay is enabled */", text)
        self.assertIn("else if (steam_overlay_is_active())", text)
        self.assertIn(
            "if (ret == ERROR_SUCCESS && steam_overlay_is_active())", text
        )
        self.assertIn("/* steam overlay is open */", text)

    def test_winex11_owner_liveness_and_valve(self):
        text = PWSI.read_text()
        self.assertIn("NtOpenEvent( &overlay_event, SYNCHRONIZE", text)
        self.assertIn("NtClose( overlay_event );", text)
        self.assertIn(FAIL_OPEN_ENV, text)
        self.assertNotIn("steam_overlay_event", text)

    def test_injected_input_always_passes_everywhere(self):
        # every suppress gate must keep the injected-input exemption.
        self.assertIn("SEND_HWMSG_INJECTED", P07.read_text())
        # valve-user-mode probes only gate non-injected reads/states;
        # the exemption lives at the win32u + winex11 hardware boundaries.
        self.assertIn("overlay_filter", PWSI.read_text())


# --------------------------------------------------------------------------
# B. Policy model (faithful port of the patched win32u C logic)


class FakeNamespace:
    """Fake BaseNamedObjects: entry exists only while owner holds it."""

    def __init__(self):
        self.objects = {}  # name -> [signaled]

    def owner_create(self, name):
        self.objects[name] = [False]

    def owner_close(self, name):
        self.objects.pop(name, None)  # owner death destroys the object

    def owner_set(self, name):
        self.objects[name][0] = True

    def owner_reset(self, name):
        self.objects[name][0] = False


class Suppressor:
    """Port of patched steam_overlay_suppresses_hardware_input.

    C mapping: layer gate -> init_steam_overlay_gate; probe open/close ->
    steam_overlay_event_is_signaled (NtOpenEvent, no cache); stretch timer ->
    steam_overlay_signaled_since + steam_overlay_max_suppress_ms.
    """

    DEFAULT_MAX_MS = 300000

    def __init__(self, ns, name, layer_on=True, max_ms=None):
        self.ns = ns
        self.name = name
        self.layer_on = layer_on
        self.max_ms = self.DEFAULT_MAX_MS if max_ms is None else max(1000, max_ms)
        self.signaled_since = 0  # C: steam_overlay_signaled_since (0 = clear)
        # Start at realistic uptime: tick 0 only exists at boot, when no
        # overlay can be signaled yet, so the 0-sentinel never collides.
        self.now = 10000

    def advance(self, ms):
        self.now += ms

    def _signaled(self):
        # C: NtOpenEvent fails -> return FALSE (fail open, no owner).
        if self.name not in self.ns.objects:
            return False
        # C: WaitForSingleObject(event, 0) then NtClose.
        return self.ns.objects[self.name][0]

    def suppresses(self, injected, is_hw):
        # C: injected/gamepad-type exemptions first.
        if injected:
            return False
        if not is_hw:
            return False
        if not self.layer_on:
            return False
        if not self._signaled():
            self.signaled_since = 0  # C: clear resets the stretch base
            return False
        if not self.signaled_since:
            self.signaled_since = self.now
        if self.now - self.signaled_since > self.max_ms:
            self.signaled_since = 0  # C: fail open, suppress解除
            return False
        return True


def deliver(sup, kind, injected=True):
    """A hardware message reaches the game unless suppressed."""
    return not sup.suppresses(injected=injected, is_hw=(kind in ("key", "mouse")))


class ScenarioTests(unittest.TestCase):
    def test_normal_open_then_close(self):
        ns, sup = FakeNamespace(), None
        sup = Suppressor(ns, EVENT)
        ns.owner_create(EVENT)
        self.assertTrue(deliver(sup, "key", injected=False))  # no overlay: pass
        ns.owner_set(EVENT)  # overlay opens
        self.assertTrue(sup.suppresses(injected=False, is_hw=True))  # suppressed
        self.assertTrue(deliver(sup, "key", injected=True))  # injected passes
        ns.owner_reset(EVENT)  # overlay closes
        self.assertTrue(deliver(sup, "key", injected=False))  # physical back
        self.assertTrue(deliver(sup, "mouse", injected=False))

    def test_press_during_overlay_release_after_close_reaches(self):
        ns = FakeNamespace()
        sup = Suppressor(ns, EVENT)
        ns.owner_create(EVENT)
        ns.owner_set(EVENT)
        events = []
        # key down while overlay open: hardware copy dropped ...
        if deliver(sup, "key", injected=False):
            events.append("down")
        self.assertEqual(events, [])
        # ... overlay closes, key up afterwards must reach the game ...
        ns.owner_reset(EVENT)
        if deliver(sup, "key", injected=False):
            events.append("up")
        self.assertEqual(events, ["up"])  # release not swallowed: no stuck key
        # injected release (lsteamclient activation-key release) always passes
        self.assertTrue(deliver(sup, "key", injected=True))

    def test_signal_then_owner_crash_recovers_physical_input(self):
        ns = FakeNamespace()
        sup = Suppressor(ns, EVENT)
        ns.owner_create(EVENT)
        ns.owner_set(EVENT)
        self.assertTrue(sup.suppresses(injected=False, is_hw=True))
        ns.owner_close(EVENT)  # owner crash: object destroyed, still "signaled" nowhere
        # same session, next probe must NOT suppress: owner-liveness main path.
        self.assertTrue(deliver(sup, "key", injected=False))
        self.assertTrue(deliver(sup, "mouse", injected=False))
        self.assertTrue(deliver(sup, "key", injected=True))
        # repeated polls stay open (no re-suppress on stale state).
        sup.advance(60_000)
        self.assertTrue(deliver(sup, "key", injected=False))

    def test_stuck_signaled_hits_fail_open_valve(self):
        ns = FakeNamespace()
        sup = Suppressor(ns, EVENT, max_ms=2000)
        ns.owner_create(EVENT)
        ns.owner_set(EVENT)
        self.assertTrue(sup.suppresses(injected=False, is_hw=True))
        sup.advance(1000)
        self.assertTrue(sup.suppresses(injected=False, is_hw=True))  # within valve
        sup.advance(1500)  # stretch = 2500ms > 2000ms valve
        self.assertTrue(deliver(sup, "key", injected=False))  # fail open
        self.assertTrue(deliver(sup, "key", injected=True))
        # overlay close resets the stretch; a fresh signal suppresses again.
        ns.owner_reset(EVENT)
        self.assertTrue(deliver(sup, "key", injected=False))
        ns.owner_set(EVENT)
        self.assertTrue(sup.suppresses(injected=False, is_hw=True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
