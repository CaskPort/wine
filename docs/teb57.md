# Native i386 TEB: sealed one-shot diagnostic

For source 3b9048dec84a7ed3fe9cc9857d186fdfd4b6aba3 only. Apply this diff as
one child commit; review before opening a same-repo draft from
diag/native-i386-teb57 to develop. No update/rerun trigger, no release. Existing
pull_request workflows may run separately. Never merge this diagnostic as-is.

valve-kernel/0003 follows 0001 + 0002. Keep x86-64's early setter, leave i386
FS setup in init_syscall_frame. No new setter or read of an unallocated TEB.
Catalog preview #61 is not on the pinned tree; regenerate the directory and
patch entries if porting onto a catalog-bearing branch.

Require plain ELF32 execution first. Baseline must fail specifically linking
the loader's set_thread_teb or retain that unresolved dynamic symbol. A
different error, green baseline, missing evidence, skip or timeout is NOT a
pass. Candidate requires an ELF32 link without that import, fresh native
win32 startup with live /proc mapping, TIB stack/self checks, and all three
unique TEB assertions from this tree's thread suite. Read actual job logs.
Record x64 and new WoW64 separately with the same patch (including PE32
under 64-bit Unix); neither is proved here. Proton build and release separate.
