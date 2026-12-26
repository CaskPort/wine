# Native Wayland host-focus tracking diagnostic (0097)

This candidate is a diagnostic, not a release or merge recommendation. It is stacked on the exact previous Wayland raw-frame split (0094), compositor move/resize ownership handoff (0095) and exit raw-frame flush (0096). Existing mouse and source-contract oracles are not reduced.

## Why this change exists

The sealed prior Wine candidate was exercised with actual Sway 1.11 Wayland pointer/keyboard seats in run [51959144400](https://github.com/CaskPort/wine/actions/runs/51959144400). Both PE32 and PE64 executed eleven tracking observations: nine actual failures (parent, same-thread child, separate owner thread, register after exit, quick reentry, delayed root pump, delayed child pump, NC leave and hover cancellation), one no-unsolicited-event pass, and one capture observation. The cursor remained at the previous Windows coordinate after verified native exit. Capture retained the genuine coordinate path. This is not evidence about arbitrary compositors.

The native root's focus and leave generation now live in the server window object rather than an artificial coordinate or posted priority message. Only full HWNDs owned by the calling process may declare their native role; the server resolves the structural root, including foreign children. A foreign child cannot publish authoritative inside/outside state for its parent. Native independent subsurfaces, structural child native roles, native role churn and retained native-subtree reparenting opt the root out until destruction. Root-level popup ownership is not treated as structural parenthood. Unknown and unsupported roots and capture retain existing coordinate behavior. Explicit leave generation lets an owner thread detect a quick leave/reentry without conflating a new registration, including delayed owner pumps. Existing shared tracking cleanup and NC behavior are reused.

The fallback is intentionally conservative: independent native subsurface and cross-process native child behavior still needs separate positive runtime verification. No claim of full Windows equivalence, KWin, Picasa, or physical input behavior.

## Verification gates

- Strict cumulative source apply, exact seven pre/post SHA-256 checkpoints, actual source-contract executable and generated server protocol; older source fixtures run at their original patch boundaries.
- Same-run artifact identity and digests, patch tree, manifest and native ABI startup gates.
- Both PE32 and PE64: unchanged prior 23 mouse/OLE operations plus physical-release and raw-exit witness, then unchanged nine-failure tracking fixture including no-unsolicited and capture controls. Tracking runs even if prior matrix fails; setup failures are not credited.
- The preceding nine-failure scope and a still-unresolved prior matrix result remain red until actual matching candidate runs demonstrate otherwise.

No owner-PC work, Codex, Hermes, merge or release.
