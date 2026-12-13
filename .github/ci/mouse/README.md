# Native Wayland mouse diagnostic

Use this only on GitHub-hosted Ubuntu runners. The caller must first authenticate the
run, commit, artifact ID and archive digest, then extract a trusted Wine install into
a clean directory. This fixture does not download, build or select a Wine revision.

Install Sway, Python 3 and the MinGW C++ compiler for the chosen architecture, plus
the normal Wine runtime dependencies. Run the following in this directory:

```sh
python3 -B -m unittest -v
bash run.sh "$verified_root" "$RUNNER_TEMP/mouse-32" 32
bash run.sh "$verified_root" "$RUNNER_TEMP/mouse-64" 64
```

Use independent jobs for each bitness and install so that the first failure cannot
hide another result. Supply a new log directory each time and retain it on failure.
The unit tests exercise synthetic traces and a mock socket, not Wine or Sway.

## Evidence

One persistent virtual pointer sends the version 1 requests defined by
[wlr-protocols](https://github.com/swaywm/wlr-protocols/tree/master/unstable).
Sway runs headless without Xwayland and with a dedicated runtime directory. Client
coordinates are calibrated from an observed motion and Sway geometry. The nonclient
cases probe the Win32 hit code before pressing; the compositor must actually move
or resize the window, then leave its rect unchanged across several unheld motions.

- `host.log`: seat, input and output metadata, operations, case boundaries, geometry
  and per-case results. Opcode 1 is motion, 2 is button, 7 is discrete scroll.
- `observer.log`: name, tick count, async buttons, message mask, x, y, value,
  capture. For timer samples the mask is double-click time, x/y are the client
  origin relative to the window and value is the cursor hit code. For OLE end
  the mask is the resulting effect and value is the HRESULT.
- `result.json`: a positive verdict requires all assertions for that case including
  unheld hover. NOT_RUN or missing data is unverified. A failed assertion may be a
  harness, platform or Wine issue. Confirm the input path before attributing cause.
- `initial.json`, `fixture.sha256`, `wine.log`, `sway.log`: setup and provenance.

Coverage is intentionally bounded. OLE is a same-process DoDragDrop with a registered
target, CF_TEXT copy and rejection outside the target rectangle. It is not a file
manager, cross-process or native Wayland drag test. Capture and nonclient drags are
distinct paths. Right click checks the WM_CONTEXTMENU request, not a rendered menu.
No KWin, hardware mouse, Picasa, XWayland, desktop image or personal files are used.
