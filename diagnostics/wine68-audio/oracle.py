"""Synthetic observations only: one continuous, aperiodic stereo stimulus, one latency."""
import numpy as np

RATE = 48000
N = 3 * RATE
BLOCK = RATE // 200  # 5 ms, short enough to catch localized dropouts
GUARD = RATE // 10


def stimulus():
    t = np.arange(N) / RATE
    # Disjoint, counter-sweeping chirps with distinct pilots and level envelopes.
    left = (9300 + 1500 * np.cos(2*np.pi*5*t)) * np.sin(2*np.pi*(330*t + 210*t*t))
    right = (7700 + 1100 * np.sin(2*np.pi*7*t)) * np.sin(2*np.pi*(3750*t - 220*t*t))
    left += 1800 * np.cos(2*np.pi*1601*t)
    right += 1300 * np.cos(2*np.pi*1999*t)
    return np.rint(np.stack((left, right), axis=1)).astype('<i2')


def require(ok, why):
    if not ok:
        raise ValueError(why)


def measure(raw, trace=None):
    require((N + 2*GUARD)*4 <= len(raw) <= 30*RATE*4 and len(raw) % 4 == 0,
            "capture length or alignment")
    observed = np.frombuffer(raw, dtype='<i2').reshape(-1, 2).astype(float)
    ref = stimulus().astype(float)
    # Estimate one shared offset, never re-sync the channels or individual blocks.
    size = 1 << (len(observed) + N - 2).bit_length()
    scores = np.zeros(len(observed) - N + 1)
    for ch in range(2):
        spec = np.fft.rfft(observed[:, ch], size) * np.fft.rfft(ref[::-1, ch], size)
        scores += np.fft.irfft(spec, size)[N-1:len(observed)]
    start = int(scores.argmax())
    stop = start + N
    require(start >= GUARD and stop + GUARD <= len(observed), "missing capture margins")
    data = observed[start:stop]
    rms = lambda s: np.sqrt(np.mean(np.square(s), axis=0))
    relative = rms(data - ref) / rms(ref)
    gain = rms(data) / rms(ref)
    blocks = lambda x: np.mean(np.square(x.reshape(-1, BLOCK, 2)), axis=1)
    windows = np.sqrt(blocks(data - ref) / blocks(ref))
    worst = windows.max()
    if trace is not None:
        bad = np.flatnonzero(windows.max(axis=1) > 0.08)
        badframes = np.flatnonzero(np.max(np.abs(data - ref), axis=1) > 32)
        audible = np.flatnonzero(np.max(np.abs(data), axis=1) > 32)
        trace.append(f'bad_5ms_blocks={len(bad)} first_blocks={bad[:8].tolist()} last_blocks={bad[-8:].tolist()}')
        trace.append(f'bad_frames={len(badframes)} first={badframes[:1].tolist()} last={badframes[-1:].tolist()}')
        if len(audible):
            trace.append(f'leading_quiet_frames={audible[0]} trailing_quiet_frames={N-1-audible[-1]}')
    metrics = "offset=%d frames=%d rms_error=%.6f,%.6f gain=%.5f,%.5f worst5ms=%.6f" % (
        start, N, *relative, *gain, worst)
    if trace is not None:
        trace.append('global_' + metrics)
        diagnose(observed, ref, start, trace)
    require(max(np.max(np.abs(observed[:start])), np.max(np.abs(observed[stop:]))) <= 32,
            "extra audio outside reference")
    require(np.max(np.abs(gain - 1)) <= 0.025, "level mismatch " + metrics)
    require(relative.max() <= 0.025 and worst <= 0.08, "waveform mismatch " + metrics)
    return metrics


def diagnose(observed, ref, start, trace):
    # Informational only: never retime or patch around a failure in measure().
    from collections import Counter
    index = {}
    for j, pair in enumerate(ref.astype('<i2').view('<u4').ravel().tolist()):
        index[pair] = j if pair not in index else None
    active = np.max(np.abs(observed), axis=1) > 32
    trace.append(f'capture_frames={len(observed)} pre_active={np.count_nonzero(active[:start])}')
    for name, lo, hi in [('pre', 0, start), ('main', start, start+N), ('post', start+N, len(observed))]:
        part = observed[lo:hi]
        hits = np.flatnonzero(active[lo:hi])
        if not len(hits):
            trace.append(f'{name}_active_frames=0')
            continue
        trace.append(f'{name}_active_frames={len(hits)} first_rel={lo+hits[0]-start} last_rel={lo+hits[-1]-start} peak={int(np.abs(part).max())}')
        # Exact stereo-pair correspondence reports repeated content or phase jumps.
        pairs = part.astype('<i2').view('<u4').ravel().tolist()
        offsets = Counter(lo+i-start-index[p] for i, p in enumerate(pairs) if index.get(p) is not None)
        trace.append(f'{name}_exact_shift_frames_count={offsets.most_common(5)}')
        if name == 'main':
            continue
        # Independently correlate any spill with the chirp for diagnostics only.
        span = part[hits[0]:hits[-1]+1][:N]
        size = 1 << (N + len(span) - 2).bit_length()
        score = np.zeros(N-len(span)+1)
        for channel in (0,1):
            product = np.fft.rfft(ref[:,channel],size)*np.fft.rfft(span[::-1,channel],size)
            score += np.fft.irfft(product,size)[len(span)-1:N]
        energy = np.concatenate(([0.0], np.cumsum(np.sum(ref**2, axis=1))))
        norm = np.sqrt(np.sum(span**2)*(energy[len(span):]-energy[:-len(span)]))
        idx = int((score/norm).argmax())
        trace.append(f'{name}_span={len(span)} best_ref={idx} cosine={score[idx]/norm[idx]:.6f}')


def self_test():
    expected = stimulus()
    def wrap(x):
        return np.pad(x, ((GUARD+375, GUARD+87), (0,0))).astype('<i2').tobytes()
    measure(wrap(expected))
    measure(wrap(np.pad(expected, ((RATE//5, RATE//5),(0,0)))))
    trace = []
    shifted = np.insert(expected, 110000, np.zeros((240,2), dtype='<i2'), axis=0)
    try:
        measure(wrap(shifted), trace)
    except ValueError as exc:
        assert str(exc) == 'extra audio outside reference'
        assert any('post_span=240 best_ref=143760 cosine=1.000000' in s for s in trace)
    else:
        raise AssertionError('accepted inserted silence')
    clipped_tail = expected.copy()
    clipped_tail[-1200:] = 0
    measure(wrap(expected + np.random.default_rng(462).integers(-2, 3, expected.shape)))
    corrupt = expected.copy()
    corrupt[23011:23251, 0] = 0
    cases = {
        "tail cutoff": wrap(clipped_tail), "silence": wrap(np.zeros_like(expected)), "swap": wrap(expected[:, ::-1]),
        "dual-mono": wrap(np.repeat(expected[:, :1], 2, axis=1)),
        "gain": wrap(expected*0.7), "inverted": wrap(-expected),
        "dropout": wrap(corrupt), "deleted": wrap(np.delete(expected, N//2, axis=0)),
        "duplicate": wrap(np.insert(expected, N//2, expected[N//2], axis=0)),
        "clip": wrap(np.clip(expected,-4096,4096)), "truncated": wrap(expected[:-GUARD]),
        "twice": wrap(np.tile(expected, (2,1))), "unaligned": wrap(expected)[:-1]}
    for label, raw in cases.items():
        try:
            measure(raw)
        except ValueError:
            continue
        raise AssertionError("accepted corrupt capture: " + label)
    print("Audio oracle: 3 synthetic positives and %d rejection controls + shifted tail passed" % len(cases))


if __name__ == "__main__":
    self_test()

