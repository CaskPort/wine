# M1b X11 input probe, preliminary implementation

These files are reviewable source; they are not wired into a required job yet.
The M1b boot PR remains an independent check. Never use a passing shell syntax
check or PE startup result as evidence that this probe passed.

- Run against the install tree extracted from the same verified WoW64 artifact.
- Xorg dummy + fvwm intentionally use a distinct display, no TCP listener and
  a fresh Wine prefix. This runner is meant for a disposable CI Linux worker,
  not a user's active desktop.
- XTest reaches a real Win32 window and emits key-down/key-up markers. Use
  separate US and JP configurations and require the Wine fuzzy detector
  result as well as the shifted character: XKB may otherwise hide detector
  regressions behind its layout-name path.
- A separate Win32 process sets the real overlay event and is killed without
  resetting it. Assert input was suppressed while it was signaled and arrives
  after the owner dies. Expect this to reveal known regressions on the current
  master; a failure is not a signal to relax coverage or change Wine patches.
- The first local Xorg dummy attempt in the shell environment could not bind a
  Unix socket. Real MinGW build, Xorg/fvwm and Wine input were not verified at
  this checkpoint. Use the runner logs to distinguish environment setup
  failure, selection failure, input loss, and explicit negative controls.

Local mocked runner control flow verifies a positive and a negative trace
case: returned keys/characters with a forced US result in the JP case still
fails. The mock does not validate actual Xorg, wine, or XTest behavior.
