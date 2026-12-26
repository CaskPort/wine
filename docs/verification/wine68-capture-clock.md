# Wine #68 capture logical clock baseline diagnostic

No product change. Exact historical successful normal WOW64 build 51620870350 and its
normal boot receipt are authenticated before use. The consumer's direct parent is
the original product head, and only diagnostic files are added.

Actual public IAudioClock and IAudioClock2 are queried in PE32 and PE64 after a
nonempty capture packet has been observed but before any capture data is released.
ReleaseBuffer(0) and reacquiring the same packet confirm stable packet position and
QPC. The first stream byte position must be a UINT64 wrap exactly bounded by pending
capture bytes, when no bytes have yet been released. This proves the defect's real
ABI visibility, not a physical clock origin.

The fixture also feeds independent native PulseAudio PCM through a private virtual
sink and captures its monitor from Wine. Exact active stereo S16/48k samples are
required; no silence stripping other than the documented all-zero monitor frames,
no crop/tolerance. Stop stability and reset/restart position receipts are recorded.
Reset zero is observed, not imposed on the defective baseline. A green diagnostic
means the old red is reproduced with capture controls, not that any product fix passed.
The source-extracted arithmetic/lifecycle candidate is separate pending review.
No Wine rebuild, owner PC, remote device, or physical microphone.
