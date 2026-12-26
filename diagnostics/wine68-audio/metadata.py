"""Finite pactl fields only; never emit arbitrary properties or process IDs."""
import re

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
        if method is None:
            # Be explicit; missing telemetry is never evidence for copy.
            method="unreported"
        if not isinstance(method,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}",method):
            raise ValueError("unexpected resample method")
        result["resample"]=method
    result["same_rate_s16_stereo"] = str(spec=="s16le 2ch 48000Hz" and cmap=="front-left,front-right").lower()
    return result

if __name__=="__main__":
    fixed={"sample_specification":"s16le 2ch 48000Hz","channel_map":"front-left,front-right","resample_method":"copy"}
    assert inspect_metadata(fixed,True)=={"spec":"s16le_2ch_48000Hz","map":"front-left,front-right","resample":"copy","same_rate_s16_stereo":"true"}
    switched=dict(fixed,sample_specification="float32le 2ch 44100Hz",resample_method="speex-float-1")
    assert inspect_metadata(switched,True)["same_rate_s16_stereo"]=="false"
    missing=dict(fixed);del missing["resample_method"]
    assert inspect_metadata(missing,True)["resample"]=="unreported"
    for bad in (dict(fixed,sample_specification=""),dict(fixed,resample_method="/private/path"),dict(fixed,channel_map="x\nsecret")):
        try: inspect_metadata(bad,True)
        except ValueError: continue
        raise AssertionError("metadata accepted invalid field")
    print("metadata controls PASS 6/6")
