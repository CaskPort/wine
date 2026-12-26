# Stage2b unchanged binary: bounded private-prefix preflight replay

The original Stage2b build succeeded. Runtime CI
[51994014116](https://github.com/CaskPort/wine/actions/runs/51994014116)
did not test the delivery change: PE32 native Xorg managed-focus setup
passed, then the bootstrap cleanup stopped with an unreadable Wine-like
process environment (PID 3515) alongside the known private lock owner PID
3472. The runner left the prefix marker, sent no signal in the cleanup
helper, and did not enter the PE32 raw motion or PE64 lanes. That is an
incomplete diagnostic, not a product regression or a runtime pass. The
authenticated evidence does not establish whether PID 3515 was transient,
exited, or was still unreadable.

## Scope and provenance

Only the diagnostic pre-signal observation and its tests change. The
workflow is new, on the same isolated diagnostic branch, and triggers only
on its own path. The old full-build workflow and product/patch tree are
unchanged. Direct parent `e5a43e3cfb7f4b8308216af032c4976e1c1b5914`,
tree `97a6adfa550adc67a780ad0fb9146824129e3aef`, patch tree
`937f0a62b3c16423e19ebdb48bacdbd5f5e73599`.

The replay verifies the exact old successful build job and failed runtime
job, both same-run artifact metadata, the ZIP digests, and the original
build-info/inner tarball seal before extracting it. The old red evidence
and the original binary are separate artifacts:

| Item | ID / size | SHA-256 |
| --- | --- | --- |
| Candidate ZIP | 17932755703 / 521242096 | 559bca04d0e3416ce65bc7b7f0dda9b44546071370c1262f278422b6cb7234c1 |
| Inner Wine tar.zst | — | a9bf7fac738b18c56767a0e149be03857ccbc0a889ec4878e1d0b75ce21f8cdf |
| Prior red ZIP | 17931767673 / 16463 | fddef47ba2af048ccdde988dd1c58ea5da5b9e7827f6b6d62bf148ab8223fafd |

The prior receipt lacks PID 3515's start time; both old and new code
reject that historical incomplete observation. It cannot be retrospectively
converted into a cleanup success. The old archive is not rewritten or
re-uploaded by this workflow.

## Diagnostic admission

- Preserve the original exact hosted repository, branch, path, marker,
  staged server, prefix inode/device, and normal pre/post cleanup rules.
- A permission error reading a Wine-like executable or environment now
  records the already-observed process start time, as well as PID/reason.
  Other scan errors, missing start time, or an unknown held owner are not
  retry-eligible.
- Only for an already proven held private server and a retry-eligible
  unknown does the diagnostic wait. It passively re-observes at most 25
  times with 0.2-second intervals (five-second deadline).
- Every observation retains the same prefix identity, held owner PID,
  and owner start time, with no known foreign member or PID reuse.
  Merely disappearing from the aggregate process scan is insufficient:
  the earlier unknown PID must be independently observed exited/zombie
  with no reuse, or live as an exact matching staged private process.
  A still-live PID missing from scope remains unresolved. A PID observed
  exited must not reappear.
- Two consecutive full admissible observations are required. Pending,
  permanent, changed-scope or ambiguous cases remain UNKNOWN with no
  cleanup command and no subsequent lane. The workflow still requires
  the original independent two-sample post-cleanup quiescence gate.
  Neither a delay nor a command return code alone proves quiescence.

The actual replay uses the same private Xorg dummy/fvwm fixture, observers,
native signed motion vectors, peer/desktop owner checks and PE32/PE64 raw
delivery oracle from Stage2b. It compiles only the hosted test observers;
it does not build Wine or change raw input policy. The earlier actual red
and the newly observed runtime results remain separate. No runtime
outcome is claimed before the hosted replay completes.
