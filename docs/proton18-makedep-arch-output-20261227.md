# Diagnostic Valve build overlay: architecture-specific module basename

Scope: one incremental build-system repair on the isolated Proton #18 Wine
donor, not a released or promoted Wine runtime. The donor contains earlier
unresolved XI2 raw-button changes and must not be treated as merge-ready.

## Symptom and evidence

Proton's genuine redist run [51965667888](https://github.com/CaskPort/proton-ge-custom/actions/runs/51965667888)
produced an authenticated package but the assembled PE32/64 launch tests in
[51970733164](https://github.com/CaskPort/proton-ge-custom/actions/runs/51970733164)
both stopped before executing the test PE, at `proton` setup_prefix line 1404
copying `files/lib/wine/x86_64-windows/vrclient_x64.dll`. The authentic asset
inventory [51971600007](https://github.com/CaskPort/proton-ge-custom/actions/runs/51971600007)
receipt 17920997394 outer ZIP SHA256
`ec791935e929cc6d3cdd2557b41db6cb77a81c47a7904d3f0437b77cfa3d8785`
confirmed exact requested x64 basename absent, but real 64-bit PE
`files/lib/wine/x86_64-windows/vrclient.dll` present. Its SHA256 is
`0b949a9b419e8488b59b7a33d8e0f3ab92f427fa1cc1532500e4cbae853de841`.
The i386 `vrclient.dll` and both native ELF64 aliases are present.

The Valve overlay already resolves the architecture-specific `module`
variable for spec and install rule selection, but `output_module()` still
called `arch_module_name(make->module, arch)` with the generic name when
creating the actual linked output. `install_program()` accepts a selection
target, not a destination rename; the generated install command installs
the basename of the selected linked file. Use the resolved `module`
variable for the output target, so link/install/uninstall/clean/debug names
agree. Ordinary modules without overrides retain their original names.

## Verification

The exact pinned c58 donor base tools/makedep.c (blob
`a5393b3db287876f12e01d2c4e5de7460f128d9e`) was copied only to a
disposable directory and exact 0001–0004 valve-build hunks applied.
The resulting source blob `469718ead13e88a34f02403e92dd4d015506ddc2`
compiled natively before and after the one-line fix (new source blob
`df5a62eebe17e43c239411b5a3ef1cff902fd0d4`). Exact pinned native Wine
tools/install compiled too. Regression:

```sh
python3 scripts/tests/test_makedep_arch_module_output.py OLD_MAKEDEP NEW_MAKEDEP WINE_INSTALL
```

This generates real Makefile rules for an external module with an
architecture-specific basename and a generic module, both i386 and x86_64,
separate specs and actual declared import-library dependencies. It runs the
generated install recipes using the real Wine install tool and synthetic,
non-executable fixture payloads. Before: wrong x64 basename installed.
After: correct x64 basename installed; i386, generic names, spec selection,
architecture-specific dependency paths unchanged; generated Makefile delta
only x64 basename references.

Actual Wine PE linking, new full Proton archive, launcher PE32/64 runtime
and controller/mouse correctness have not yet been established. This
patch does not rename or fabricate packaged DLLs. The next full build
must run the strict patch-application, protected SDK and archive gates.
