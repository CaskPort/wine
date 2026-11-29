# WineHQ 11.23 X11 mode-switch baseline

Tested the same unpatched WineHQ 11.23 build (source `6a4bd25bb98dd0a840bef4a5ee8e8f4e07f3a987`) and [PE32+ mode probe](wsi-mode-probe.c) in an offline Debian QEMU guest, Xorg dummy DUMMY0, Openbox, fresh disjoint prefixes. The only Wine setting changed was HKCU\Software\Wine\X11 Driver / EmulateModeset (REG_SZ Y), queried before the second run. No change to Wine binaries, physical displays or the fork. For each case the probe found a resolution accepted by CDS_TEST, applied it with CDS_FULLSCREEN, captured Windows mode and WM_DISPLAYCHANGE, sampled one XTest click, and explicitly restored the original mode. XRandR was sampled separately.

| Case | Windows before → during → restored | Native XRandR before → during → restored | Input sample |
|---|---|---|---|
| Stock default | 1280×1024 → 640×480 → 1280×1024 | 1280×1024 → 640×480 → 1280×1024 | X11 (200,150), Windows (200,150) |
| Stock EmulateModeset=Y | 1280×1024 → 640×480 → 1280×1024 | 1280×1024 → 1280×1024 → 1280×1024 | X11 (200,150), Windows (100,59) |

Both probe exits 0; both cases saw display-change messages for 640×480 and 1280×1024, and successful restore. The probe asserts click receipt, not mathematical coordinate correctness. The emulated coordinate is consistent with a 2× scale and 32-pixel vertical letterbox per side; more points and hit targets are needed before promoting that to an input-correctness gate. In the prior single-mode Xvfb setup both cases exited 77 (no distinct supported mode); neither was a pass.

**Implication:** Generic physical-output-preserving mode emulation already works on stock 11.23 for this ordinary X11 case. That is not evidence for removing the Valve bundle: the [pinned Valve source](https://github.com/ValveSoftware/wine/blob/5b557605b4e51f0853ec8e0e4f0eb536c669fae3/dlls/win32u/sysparams.c#L4629-L4647) includes a distinct `steamcompmgr` acknowledgement path with different mode-list/default policy. No Gamescope, hardware or full WSI candidate was tested. Next use the same harness against a dependency-complete candidate, with Gamescope parity gated on actual detection of the compositor.
