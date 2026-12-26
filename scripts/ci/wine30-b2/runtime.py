#!/usr/bin/env python3
"""Fixed WineHQ winetest B2 runtime lane; hosted disposable prefixes only."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import struct
import subprocess
import time

HERE = Path(__file__).resolve().parent
COMPARATOR = HERE.parents[1] / "compare-winetest.py"
if hashlib.sha256(COMPARATOR.read_bytes()).hexdigest() != "77e5017f8395123e91a8359a7fa9e80d2c1f4aa9f66bf25c049b9f5419191d15":
    raise ValueError("not the exact #80 comparator")
spec = importlib.util.spec_from_file_location("b2_comparator", COMPARATOR)
cmp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cmp)
FILTERS = ["user32:input", "user32:msg", "dinput", "xinput1_3", "win32u"]
MODULES = {x.split(":")[0] for x in cmp.EXPECTED}
CAP = 32 * 1024 * 1024


def req(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pe(path, bits):
    with path.open("rb") as f:
        h = f.read(64)
        req(len(h) == 64 and h[:2] == b"MZ", "missing PE DOS header")
        f.seek(struct.unpack_from("<I", h, 60)[0])
        req(f.read(4) == b"PE\0\0" and
            f.read(2) == struct.pack("<H", {32: 0x14c, 64: 0x8664}[bits]), "wrong PE ABI")


def windows_path(p):
    return "Z:" + str(p.resolve()).replace("/", "\\")


def stop(p):
    if p.poll() is not None:
        return False
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=5)
        try:
            os.killpg(p.pid, 0)
        except ProcessLookupError:
            return True
        os.killpg(p.pid, signal.SIGKILL)
        return False
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait(timeout=5)
        return False
    except ProcessLookupError:
        return False


def run(args, env, log, seconds=30, allowed=(0,), monitored=(), owned_groups=None):
    """Regular log files avoid inherited pipe hangs; never kill unrelated jobs."""
    with log.open("xb") as out:
        p = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                             stdout=out, stderr=subprocess.STDOUT,
                             start_new_session=True)
        if owned_groups is not None:
            owned_groups.append(p.pid)
        try:
            deadline = time.monotonic() + seconds
            while p.poll() is None:
                if (time.monotonic() > deadline or
                        any(x.exists() and x.stat().st_size > CAP for x in (log, *monitored))):
                    stop(p)
                    raise ValueError(f"timeout or log overflow: {log.name}")
                time.sleep(.1)
            req(p.returncode in allowed, f"{log.name}: exit {p.returncode}")
            req(all(not x.exists() or x.stat().st_size <= CAP for x in (log, *monitored)),
                "log overflow")
            return p.returncode
        except BaseException:
            if p.poll() is None:
                stop(p)
            raise


def ready(args, env, probes, pred, seconds=20):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        req(all(p.poll() is None for p in probes), "display/audio process exited unexpectedly")
        try:
            r = subprocess.run(args, env=env, check=False, capture_output=True, timeout=2)
            if r.returncode == 0 and pred(r.stdout):
                return r.stdout
        except subprocess.TimeoutExpired:
            pass
        time.sleep(.2)
    raise ValueError("display/audio readiness timeout")


def raw_check(path, parsed, code):
    text = path.read_text(errors="strict")
    starts = list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+) start [^\n]*$", text))
    done = list(re.finditer(r"(?m)^([a-z0-9_]+:[a-z0-9_]+):[0-9a-f]+ done \((-?[0-9]+)\)[^\n]*$", text))
    req(sorted(m.group(1) for m in starts) == sorted(cmp.EXPECTED), "raw start inventory")
    req(sorted(m.group(1) for m in done) == sorted(cmp.EXPECTED), "raw end inventory")
    summaries={}
    for start,end in zip(starts,done):
        k=start.group(1)
        req(end.group(1)==k and start.end()<end.start(), "raw subtest sequence")
        body=text[start.end():end.start()]
        row=parsed[k]
        req(not row["incomplete"], f"{k}: incomplete XML")
        muted=re.findall(r"Silenced [0-9]+ todos, ([0-9]+) skips and [0-9]+ traces\.",body)
        req(all(int(x)==0 for x in muted), f"{k}: muted skip")
        counts=re.findall(r" ([0-9]+) tests executed \(([0-9]+) marked as todo, ([0-9]+) as flaky, ([0-9]+) failures?\), ([0-9]+) skipped\.",body)
        req(bool(counts), f"{k}: missing raw test summary")
        total,todo,flaky,fail,skip=[sum(int(x[i]) for x in counts) for i in range(5)]
        req(total==row["tests"] and fail==row["failures"] and skip==row["skipped"]==0,
            f"{k}: raw assertion summary/XML disagreement")
        req(todo+flaky+fail<=total, f"{k}: impossible raw assertion categories")
        req(int(end.group(2)) == min(row["failures"], 255), f"{k}: raw exit/XML disagreement")
        summaries[k]=dict(tests=total,todo=todo,flaky=flaky,failures=fail,skipped=skip)
    req(code == (3 if any(parsed[k]["failures"] for k in cmp.EXPECTED) else 0),
        "winetest exit/XML disagreement")
    return summaries


def inventory(path, module):
    text = path.read_text(errors="strict")
    match = re.search(r"(?m)^Valid test names:\s*\n((?:[ \t]+[a-z0-9_]+\s*\n)+)", text)
    req(match is not None, f"missing test list: {module}")
    names = match.group(1).split()
    required = {k.split(":")[1] for k in cmp.EXPECTED if k.startswith(module + ":")}
    req(len(names) == len(set(names)) and required <= set(names), f"missing subtests: {module}")
    if module != "user32":
        req(set(names) == required, f"unexpected subtests for full module: {module}")
    return sorted(names)


def wait_hives(prefix):
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        paths = [prefix / x for x in ("system.reg", "user.reg", "userdef.reg")]
        if all(p.is_file() and p.stat().st_size > 32 and
               p.read_bytes()[:23].startswith(b"WINE REGISTRY Version 2") for p in paths):
            return
        time.sleep(.5)
    raise ValueError("missing persisted registry hives")


def lock_quiescent(prefix, base=None):
    """WineHQ server/request.c derives Linux lock from prefix dev/ino.
    F_SETLK of the same single byte independently proves no current owner;
    wineserver -w discards its internal fcntl return in server/main.c.
    """
    name = prefix.stat()
    req(stat.S_ISDIR(name.st_mode) and name.st_uid == os.getuid() and
        not prefix.is_symlink(), "invalid private prefix identity")
    if base is None:
        base = Path(f"/tmp/.wine-{os.getuid()}")
    server_dir = base / f"server-{name.st_dev:x}-{name.st_ino:x}"
    # Validate existing root/server directory, do not create or repair them.
    for parent in (base, server_dir):
        st = parent.lstat()
        req(stat.S_ISDIR(st.st_mode) and st.st_uid == os.getuid() and
            stat.S_IMODE(st.st_mode) & 0o077 == 0, "invalid Wine lock directory")
    lock = server_dir / "lock"
    before=lock.lstat()
    req(stat.S_ISREG(before.st_mode), "not a regular Wine lock")
    fd = os.open(lock, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    try:
        st = os.fstat(fd)
        req(stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid() and
            stat.S_IMODE(st.st_mode) & 0o077 == 0 and
            (st.st_dev, st.st_ino) == (before.st_dev,before.st_ino),
            "invalid Wine lock identity")
        try:
            fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 1, 0, os.SEEK_SET)
        except OSError as e:
            raise ValueError("Wine server lock still held or lock proof failed") from e
        req((st.st_dev,st.st_ino)==(lock.lstat().st_dev,lock.lstat().st_ino)
            and (name.st_dev,name.st_ino)==(prefix.stat().st_dev,prefix.stat().st_ino),
            "Wine lock or prefix changed during proof")
    finally:
        os.close(fd)  # releases temporary lock; file bytes/mode unchanged


def quiesce_server(server, env, report, prefix, tag, owned_groups, proof=lock_quiescent):
    # -k exits 1 on already-exited idle stock server; -w is still mandatory.
    killed = run([str(server), "-k"], env, report/(tag+"-kill.log"), 15, allowed=(0,1))
    waited = run([str(server), "-w"], env, report/(tag+"-wait.log"), 30)
    deadline=time.monotonic()+10
    while owned_groups:
        remaining=[]
        for pgid in owned_groups:
            try:
                os.killpg(pgid,0)
            except ProcessLookupError:
                continue
            remaining.append(pgid)
        owned_groups[:]=remaining
        if not remaining:
            break
        req(time.monotonic()<deadline, "owned Wine process group retained after quiescence")
        time.sleep(.2)
    proof(prefix)
    return dict(tag=tag, kill_exit=killed, wait_exit=waited,
                lock_unowned=True, owned_groups_gone=True)


def lane(install, exe, boot, work, report, bits):
    req(os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted", "hosted runner only")
    pe(exe, bits)
    pe(boot, bits)
    wine = install / "bin/wine"
    server = install / "bin/wineserver"
    for binary in (wine, server, install / "lib/wine/x86_64-unix/ntdll.so",
                   install / "lib/wine/x86_64-unix/winex11.so"):
        req(binary.is_file(), "missing installed runtime: " + str(binary))
    work.mkdir(mode=0o700)
    report.mkdir(mode=0o700)
    home, runtime = work/"home", work/"runtime"
    home.mkdir(mode=0o700)
    runtime.mkdir(mode=0o700)
    for name in ("Desktop", "Documents"):
        (home/name).mkdir()
    env = {"PATH": str(install/"bin")+":/usr/bin:/bin",
           "HOME": str(home), "XDG_RUNTIME_DIR": str(runtime),
           "LC_ALL": "C.UTF-8", "TZ": "UTC",
           "WINELOADER": str(wine), "WINESERVER": str(server),
           "WINEDEBUG": "err-all,fixme-all", "LP_NUM_THREADS": "4",
           "WINETEST_PLATFORM": "wine", "WINETEST_DEBUG": "1",
           "WINETEST_INTERACTIVE": "0", "WINETEST_MUTE_THRESHOLD": "2147483647",
           "WINETEST_REPORT_SUCCESS": "0", "WINETEST_REPORT_FLAKY": "0",
           "WINETEST_COLOR": "0",
           "WINEDLLOVERRIDES": "mscoree,mshtml=",
           "PULSE_SERVER": "unix:" + str(runtime/"pulse-native")}
    children = []
    prefix = None
    quiesce_id = 0
    owned_groups = []
    quiescence = []

    def quiesce():
        nonlocal prefix, quiesce_id
        if prefix is not None:
            quiesce_id += 1
            tag = prefix.name + f"-{quiesce_id}"
            quiescence.append(quiesce_server(server,env,report,prefix,tag,owned_groups))
            (report/"quiescence.json").write_text(json.dumps(quiescence,sort_keys=True)+"\n")
            prefix = None

    def setup_prefix(name):
        nonlocal prefix
        prefix = work/name
        req(not prefix.exists(), "not fresh prefix")
        env["WINEPREFIX"] = str(prefix)
        run([str(wine), str(boot)], env, report/(name+"-boot.log"), 120, owned_groups=owned_groups)
        req((report/(name+"-boot.log")).read_text().splitlines().count(
            f"wow64-probe-ok:{bits}") == 1, "PE startup marker")
        wait_hives(prefix)
        quiesce()
        prefix = work/name

    def launch(args, name, **kwargs):
        f = (report/name).open("xb")
        try:
            p = subprocess.Popen(args, env=env, stdin=subprocess.DEVNULL,
                                 stdout=f, stderr=subprocess.STDOUT,
                                 start_new_session=True, **kwargs)
        finally:
            f.close()
        children.append(p)
        return p

    cleanup_ok = False
    try:
        auth = work/"Xauthority"
        auth.touch(mode=0o600)
        cookie = os.urandom(16).hex()
        subprocess.run(["xauth","-f",str(auth),"add",":0",".",cookie],
                       env=env, check=True, capture_output=True, timeout=5)
        env["XAUTHORITY"] = str(auth)
        with (work/"display").open("xb") as fd:
            xorg = launch(["/usr/lib/xorg/Xorg","-config",str(HERE/"xorg.conf"),
                           "-logfile",str(report/"Xorg.log"),"-displayfd",str(fd.fileno()),
                           "-auth",str(auth),"-nolisten","tcp","-noreset","-dpi","96"],
                          "Xorg.console.log", pass_fds=(fd.fileno(),))
            until = time.monotonic()+20
            while not (work/"display").stat().st_size:
                req(time.monotonic()<until and xorg.poll() is None, "Xorg startup")
                time.sleep(.1)
        d = (work/"display").read_text().strip()
        req(d.isdecimal(), "invalid display id")
        env["DISPLAY"] = ":"+d
        if d != "0":
            subprocess.run(["xauth","-f",str(auth),"add",":"+d,".",cookie],
                           env=env,check=True,capture_output=True,timeout=5)
        display = ready(["xdpyinfo"], env, children,
                        lambda b: b"1280x720 pixels" in b and b"XTEST" in b
                        and b"96x96 dots per inch" in b
                        and re.search(rb"depth of root window:\s+24 planes", b))
        (report/"xdpyinfo.txt").write_bytes(display)
        req(re.search(rb"DUMMY\(0\)", (report/"Xorg.log").read_bytes()), "not Xorg dummy")
        launch(["fvwm","-f",str(HERE/"fvwm.conf")], "fvwm.log")
        wm = ready(["xprop","-root","_NET_SUPPORTING_WM_CHECK"],env,children,
                   lambda b: b"window id #" in b)
        (report/"wm.txt").write_bytes(wm)
        launch(["pulseaudio","-n","--daemonize=no","--exit-idle-time=-1","--log-target=stderr",
                "-L","module-native-protocol-unix socket="+str(runtime/"pulse-native"),
                "-L","module-null-sink sink_name=b2null"], "pulse.log")
        pa = ready(["pactl","info"],env,children,lambda b:b"Default Sink: b2null" in b)
        (report/"pulse-info.txt").write_bytes(pa)
        setup_prefix("preflight")
        extract = work/"extracted"
        # -x executes immediately during option parsing; filters precede it.
        run([str(wine),str(exe),"-c",*FILTERS,"-x",windows_path(extract)],
            env,report/"extract.log",120,owned_groups=owned_groups)
        actual = {x.name for x in extract.iterdir()}
        req(actual == {m+"_test.exe" for m in MODULES}, "unexpected embedded module inventory")
        inventories = {}
        for module in sorted(MODULES):
            test = extract/(module+"_test.exe")
            pe(test,bits)
            log = report/(module+"-list.log")
            run([str(wine),str(test),"--list"],env,log,60,owned_groups=owned_groups)
            inventories[module] = {"names": inventory(log,module), "sha256":sha(test)}
        quiesce()
        setup_prefix("test")
        raw, xml = report/"winetest.log", report/"winetest.xml"
        cmd = [str(wine),str(exe),"-c","-e","-q","-w","120",
               "-o",windows_path(raw),"-J",windows_path(xml),*FILTERS]
        code = run(cmd,env,report/"winetest-console.log",1500,allowed=(0,3),
                   monitored=(raw,xml),owned_groups=owned_groups)
        quiesce()
        parsed = cmp.parse(xml)
        raw_summaries=raw_check(raw,parsed,code)
        req(all(p.poll() is None for p in children), "display/audio died during tests")
        receipt = dict(bits=bits, oracle_sha256=sha(exe), filters=FILTERS, raw_summaries=raw_summaries,
                       modules=inventories, wine_sha256=sha(wine), server_sha256=sha(server),
                       boot_sha256=sha(boot), raw_sha256=sha(raw), xml_sha256=sha(xml),
                       exit=code, display="Xorg dummy 1280x720 dpi96 / fvwm / XTEST",
                       gecko_mono="disabled", locale="C.UTF-8",
                       pulse="isolated b2null", per_test_timeout=120,
                       hives_persisted=True)
    finally:
        try:
            quiesce()
        finally:
            cleanup_ok = all([stop(p) for p in reversed(children)])
            (report/"cleanup.json").write_text(json.dumps({"known_clean":cleanup_ok})+"\n")
        req(cleanup_ok, "unknown display/audio cleanup")
    receipt["cleanup_known_clean"] = cleanup_ok
    (report/"receipt.json").write_text(json.dumps(receipt,sort_keys=True,indent=2)+"\n")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("install",type=Path)
    p.add_argument("oracle",type=Path)
    p.add_argument("boot",type=Path)
    p.add_argument("work",type=Path)
    p.add_argument("report",type=Path)
    p.add_argument("bits",type=int,choices=(32,64))
    a=p.parse_args()
    lane(a.install.resolve(),a.oracle.resolve(),a.boot.resolve(),
         a.work.resolve(),a.report.resolve(),a.bits)


if __name__=="__main__":
    main()
