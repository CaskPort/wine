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
    require(max(np.max(np.abs(observed[:start])), np.max(np.abs(observed[stop:]))) <= 32,
            "extra audio outside reference")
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
    require(np.max(np.abs(gain - 1)) <= 0.025, "level mismatch " + metrics)
    require(relative.max() <= 0.025 and worst <= 0.08, "waveform mismatch " + metrics)
    return metrics


def self_test():
    expected = stimulus()
    def wrap(x):
        return np.pad(x, ((GUARD+375, GUARD+87), (0,0))).astype('<i2').tobytes()
    measure(wrap(expected))
    measure(wrap(np.pad(expected, ((RATE//5, RATE//5),(0,0)))))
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
    print("Audio oracle: 3 synthetic positives and %d rejection controls passed" % len(cases))


if __name__ == "__main__":
    self_test()
