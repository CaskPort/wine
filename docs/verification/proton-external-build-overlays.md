# External Proton build overlays

This source lane starts at Wine commit
`3b9048dec84a7ed3fe9cc9857d186fdfd4b6aba3` (tree
`617a1b9c6b7fdddfc41ca22ae5268681a09632b6`), the exact Wine
pin of Proton #9. It does not carry the later XI2 raw-button
dispatch restoration. The original Proton #18 Wine pin differs from
this base only by that restoration and removal of an unregistered
named-pipe close helper. The latter build-only correction is retained.

## Build repairs

- `valve-build/0002`: external-module typelib imports must not scan
  unrelated global entries.
- `valve-build/0003`: external modules resolve already-built Wine
  import libraries from the matching PE architecture.
- `valve-build/0004`: locate a unique built import-library alias
  in that architecture; ambiguity and absence must remain fatal.
- `valve-build/0005`: output names use the already resolved
  architecture-specific module name. This makes link, install and
  uninstall use the same basename; e.g. vrclient_x64.dll differs from
  the generic vrclient.dll. No packaged DLL rename or copy workaround.
- `valve-runtime-server/0001`: remove the obsolete periodic-save
  declaration; `0002`: remove the unregistered named-pipe close
  helper. Both are compiler hygiene, not registry persistence or
  named-pipe behavior changes.
- `valve-kernel/0002`: the TEB initializer called here exists only
  for the AMD64 build, not native i386.
- `ge-wineland-child-rendering/0093` and `0094`: remove only
  unused EGL declarations/helpers and unreferenced window-state helper.
- `valve-graphics-wsi/0002`: suppress the two original unused-code
  warnings without restoring the disabled raw-button dispatch.
  The getter still executes and the uncalled function body is intact.

## Exact source verification

The public base archive was reconstructed to the exact Git tree above.
Both cumulative `scripts/apply-patches.sh --all --check --backend
git-apply` and real strict application passed 106 patchsets / 659
files on a fresh extraction. The existing 0001 graphics overlay is
unchanged (Git blob `2347a430b9f6394a437b4a4a03676ba2cc3a9081`).
The actual resulting mouse source has no XI_RawButtonPress/Release
cases in X11DRV_GenericEvent.

With the exact fully applied source, reverse/apply of makedep 0005
was checked and native makedep was compiled both before and after.
The real generated Makefile and Wine install tool regression passed
on synthetic, non-executable module fixtures. Exact overridden x64
output basename changes, ordinary module and i386 names, spec and
architecture-specific import dependencies remain unchanged.

`test_disabled_xi2_build.py` takes fully applied before and after
mouse.c source; it extracts actual enable and raw handler bodies,
compiles them using independent minimal mock declarations and real GCC
with unused-variable/function errors treated as fatal, detects both
original warnings, verifies the corrected compile, and asserts that
the dispatch and raw handler body are unchanged. It is not a full
Winex11.drv compile or runtime input test.

## Prior package evidence and remaining gates

The isolated diagnostic donor (not this source lane) built Proton in
[51973939368](https://github.com/CaskPort/proton-ge-custom/actions/runs/51973939368);
the corresponding archive verified 70/70 staged and packaged asset
rows and actual default PE32/64, direct PE32/64, UMU32/64 and DXVK64
prefix/launcher smoke in
[51979877129](https://github.com/CaskPort/proton-ge-custom/actions/runs/51979877129).
This is not proof of the clean donor build, real graphics/game runtime,
mouse buttons, controller/haptics, or release readiness.

The clean exact donor must receive strict combined Proton preparation,
targeted native/PE compile checks, a full protected SDK redist build
and exact-archive fresh-prefix launcher tests. Never infer success
from the old diagnostic archive. Do not re-enable raw input dispatch
to silence compiler errors, weaken the container security policy, or
treat hardware-specific behavior as covered by a build/boot test.
