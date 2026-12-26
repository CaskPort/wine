"""Finite pactl fields only; never emit arbitrary properties or process IDs."""
import hashlib
import json
import re

# PulseAudio v16.1 src/pulsecore/resampler.c:773-809. The actual runner
# version was 16.1. A syntactically safe but unrecognized token is not a
# named method; retain only a bounded fingerprint for diagnostics.
METHODS = {
    "src-sinc-best-quality","src-sinc-medium-quality","src-sinc-fastest",
    "src-zero-order-hold","src-linear","trivial","ffmpeg","auto","copy",
    "peaks","soxr-mq","soxr-hq","soxr-vhq",
} | {f"speex-{kind}-{q}" for kind in ("float","fixed") for q in range(11)}

def unexpected_method(value):
    if isinstance(value,str):
        # Never place an arbitrary raw string in the receipt. Fingerprint
        # only the first 256 Unicode codepoints, labelled if truncated.
        sample=value[:256]
        sha=hashlib.sha256(sample.encode("utf-8","surrogatepass")).hexdigest()
        shape="safe-word" if re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",value) else "other"
        return f"unexpected resample method type=string shape={shape} token_prefix_sha256={sha} prefix_chars={len(sample)} truncated={str(len(value)>256).lower()}"
    typename=type(value).__name__
    if typename not in ("bool","int","float","list","dict"):
        typename="other"
    return f"unexpected resample method type={typename}"

def inspect_latencies(item, endpoint):
    """Informational bounded pactl microseconds; invalid/missing not inferred zero."""
    if endpoint not in ("sink","source"):
        raise ValueError("unexpected latency endpoint")
    result={}
    for key in ("buffer_latency_usec",endpoint+"_latency_usec"):
        v=item.get(key)
        if type(v) in (int,float) and 0<=v<=60_000_000:
            result[key]=f"{v:.2f}"
        else:
            result[key]="unreported"
    return result

def inspect_metadata(item, include_method=False):
    spec = item.get("sample_specification")
    cmap = item.get("channel_map")
    if not isinstance(spec,str) or not re.fullmatch(r"(?:s16le|s32le|s24le|float32le|u8) [1-9][0-9]?ch [1-9][0-9]{3,5}Hz",spec):
        raise ValueError("missing or unsupported sample specification")
    if not isinstance(cmap,str) or not re.fullmatch(r"[a-z0-9-]+(?:,[a-z0-9-]+){0,31}",cmap):
        raise ValueError("missing or unsupported channel map")
    result={"spec":spec.replace(" ","_"),"map":cmap}
    if include_method:
        method=item.get("resample_method")
        # pactl v16.1 prints a C NULL string as JSON ""; this is a valid
        # unreported method, not the literal enumerated method "copy".
        if "resample_method" not in item:
            result.update(resample="unreported",resample_field="missing")
        elif method is None:
            result.update(resample="unreported",resample_field="null")
        elif isinstance(method,str) and method=="":
            result.update(resample="unreported",resample_field="empty")
        elif isinstance(method,str) and method in METHODS:
            result.update(resample=method,resample_field="recognized")
        else:
            raise ValueError(unexpected_method(method))
    result["same_rate_s16_stereo"] = str(spec=="s16le 2ch 48000Hz" and cmap=="front-left,front-right").lower()
    return result

if __name__=="__main__":
    fixed={"sample_specification":"s16le 2ch 48000Hz","channel_map":"front-left,front-right","resample_method":"copy"}
    assert inspect_metadata(fixed,True)=={"spec":"s16le_2ch_48000Hz","map":"front-left,front-right","resample":"copy","resample_field":"recognized","same_rate_s16_stereo":"true"}
    switched=dict(fixed,sample_specification="float32le 2ch 44100Hz",resample_method="speex-float-1")
    assert inspect_metadata(switched,True)["same_rate_s16_stereo"]=="false"
    assert inspect_metadata(switched,True)["resample"]=="speex-float-1"
    missing=dict(fixed);del missing["resample_method"]
    for item,origin in ((missing,"missing"),(dict(fixed,resample_method=None),"null"),
                        ({**fixed,**json.loads('{"resample_method":""}') },"empty")):
        row=inspect_metadata(item,True)
        assert row["resample"]=="unreported" and row["resample_field"]==origin
        assert row["same_rate_s16_stereo"]=="true"
    for method in METHODS:
        row=inspect_metadata(dict(fixed,resample_method=method),True)
        assert row["resample"]==method and row["resample_field"]=="recognized"
    for bad in (dict(fixed,sample_specification=""),dict(fixed,channel_map="x\nsecret")):
        try: inspect_metadata(bad,True)
        except ValueError: continue
        raise AssertionError("metadata accepted invalid field")
    for token in ("/private/path","n/a","unrecognized-word","x"*1024,False,{},[],2):
        try: inspect_metadata(dict(fixed,resample_method=token),True)
        except ValueError as exc:
            reason=str(exc)
            assert reason.startswith("unexpected resample method type=") and len(reason)<=200
            if isinstance(token,str):
                assert hashlib.sha256(token[:256].encode()).hexdigest() in reason
                assert f"truncated={str(len(token)>256).lower()}" in reason
                assert token not in reason
            continue
        raise AssertionError("metadata accepted unexpected method")
    assert inspect_latencies({"buffer_latency_usec":1234.5,"sink_latency_usec":0},"sink")=={
        "buffer_latency_usec":"1234.50","sink_latency_usec":"0.00"}
    for bad in (None,-1,float("nan"),float("inf"),True,"123",10**100):
        assert inspect_latencies({"source_latency_usec":bad},"source")=={
            "buffer_latency_usec":"unreported","source_latency_usec":"unreported"}
    print(f"metadata and latency controls PASS: 3 unreported forms, {len(METHODS)} recognized methods, 10 negative token/spec/map controls; latency positive + 7 invalid controls")
