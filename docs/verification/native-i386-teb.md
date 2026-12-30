# Native i386 ntdll link and debug-register cache fixes (#69)

## Product scope

This change adds only two patches to the existing `valve-kernel` series
on Wine #59 ([6412bf8](https://github.com/CaskPort/wine/tree/6412bf8f4074ee229683e0c9d69ae3b42361cbda),
Wine 12.0-rc1). No diagnostic workflow, media patch, synchronization
change, runtime environment change, or direct edit to upstream source
is included.

- `0003-ntdll-limit-early-teb-call-to-x86-64.patch`: remove the
  i386 branch of the early call to `set_thread_teb` in `loader.c`.
  Native i386 has no such setter; its existing FS setup runs through
  `init_syscall_frame`. Keep the x86-64 call unchanged.
- `0004-ntdll-use-explicit-i386-debug-register-thread-data.patch`:
  use the existing explicit per-thread pointers for all 19 obsolete
  zero-argument `x86_thread_data()` debug-register cache accesses
  in `signal_i386.c`: 13 in `NtGetContextThread`, 6 in resume/init.
  Existing alternate-context, suspend, cache and server-path conditions
  and assembly comments remain untouched.

Both patches are byte-identical to the source fixes tested on the
separate native-i386 diagnostic producer
[1219414d](https://github.com/CaskPort/wine/tree/1219414ddfb858eae2c5c324064b1443c318a405).
The older #57/#69 Wine pin has a different Valve-kernel 0001 donor
that already uses the explicit pointers; do not stack 0004 on that
older donor merely because its diagnostics also used an early-TEB
fix. The current #59 donor matches the tested Wine 12.0-rc1 producer.
The unrelated #68 media changes are not required by these two source
fixes.

## Candidate-specific source verification (no Wine build)

On a disposable exact #59 touched-file source shadow, the unmodified
stack passed strict dry-run and cumulative real application
(106 patchsets / 649 files). The two-patch candidate passed both
(106 patchsets / 651 files). The complete touched-source inventories
contained 602 files each; only the following two source files changed.
Their exact Git post-image IDs equal the sealed producer's source
manifest:

| Source | Baseline blob | Candidate / actual producer blob |
| --- | --- | --- |
| `dlls/ntdll/unix/loader.c` | `fbc34d2e3c49cb42a33b6ef8d4905aa709c945aa` | `a1a7a16530ef3eb956b0dc1b847dcc82ec6657a2` |
| `dlls/ntdll/unix/signal_i386.c` | `70a3bccef442d3e59eb270aafea2ce3e516a0f85` | `7d75d5ee53bccd628cb1237310439f2d204b7b5f` |

The original extracted-source tests from the sealed producer were
independently rerun against the clean #59 candidate:

- [TEB linkage test](https://github.com/CaskPort/wine/blob/1219414ddfb858eae2c5c324064b1443c318a405/diagnostics/wine68-native-i386/test_source.py):
  old ELF32 undefined-symbol link rejected; fixed ELF32 link succeeds;
  x86-64 disassembly and relocations identical.
- [Debug-register cache test](https://github.com/CaskPort/wine/blob/1219414ddfb858eae2c5c324064b1443c318a405/diagnostics/wine68-native-i386/test-debug-registers.py):
  old 19 obsolete calls fail compilation; fixed source compiles/links
  ELF32 and host-native extracted data-flow control passes. Local native
  ELF32 execution was not performed in this isolated assessment.

## Prior actual hosted evidence (separate diagnostic package)

The diagnostic producer
[51639778198](https://github.com/CaskPort/wine/actions/runs/51639778198)
used #59 plus the unrelated #68 media patches and the exact two
native-i386 source patches. It observed the real native signal-object
19-error baseline and fixed ELF32 compile, the old early-TEB unresolved
symbol and fixed native link, then full native i386 build/install and
a sealed archive (17790229910, inner SHA-256
`f68c21357f2235160b134b8b67eae5887a6fa82a7ceae2f36baa2eeb65df4ca4`).
The initial runtime gate stopped because the on-disk fresh registry
was not yet written; that historical failure is retained.

The same exact archive was later replayed in
[51953599491](https://github.com/CaskPort/wine/actions/runs/51953599491):
a fresh PE32 explicit-flush control produced real registry hives with
`#arch=win32`, staged live ELF32 loader and ntdll mappings, the PE32
TIB probe, and all 58 ntdll thread assertions (0 failures/0 skips).
That control is not a product registry fix. The independent passive
timer witness [51955640664](https://github.com/CaskPort/wine/actions/runs/51955640664)
observed the unmodified registry timer persist its marker and all three
hives with the same server still alive, approximately 30.4 seconds
from boot launch. The prior 20-second waiting observation remains
historical and is not overwritten.

These are actual results for the sealed diagnostic package and the
source-image identity checks, not a runtime certification of a newly
built clean #59 candidate. No native build, launch, WoW64 regression
run, merge, release, or Proton pin update is claimed for this payload.
