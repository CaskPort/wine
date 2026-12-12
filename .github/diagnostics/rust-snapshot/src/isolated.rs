use crate::scope::Exe;
use anyhow::{ensure, Result};
use std::{
    os::unix::{io::AsRawFd, process::CommandExt},
    path::Path,
    process::{Command, Stdio},
};

// No inherited display, session bus, network, shared prefix or terminal.
const START: &str = r#"
set -eu
test "$(id -u)" != 0
test ! -S /tmp/.X11-unix/X89
test ! -e /run/user
test ! -e /tmp/cp-outside
test ! -e /proc/1/root/tmp/cp-outside
test ! -S /var/run/docker.sock
python3 -c '
import socket,os
for address in ("\0/tmp/.X11-unix/X89","\0cp-sibling-test","/tmp/cp-outside"):
    with socket.socket(socket.AF_UNIX) as s:
        if not s.connect_ex(address): raise SystemExit(70)
assert not any(k in os.environ for k in ("DBUS_SESSION_BUS_ADDRESS","WAYLAND_DISPLAY","CP_FRAME_ONCE"))
'
cat >/tmp/client.exe
mkdir -m700 /tmp/home /tmp/xdg
Xvfb :77 -screen 0 1280x720x24 -nolisten tcp -noreset &
xpid=$!
trap 'kill "$xpid" 2>/dev/null || true' EXIT
for i in $(seq 1 100); do test ! -S /tmp/.X11-unix/X77 || break; sleep .1; done
test -S /tmp/.X11-unix/X77
/runtime/bin/wine wineboot -u
/runtime/bin/wine /tmp/client.exe "$@"
"#;
pub fn run(args: &[String]) -> Result<()> {
    ensure!(args.len() >= 2, "isolated RUNTIME EXE [ARGS]");
    let runtime = Path::new(&args[0]).canonicalize()?;
    ensure!(
        runtime.join("bin/wine").is_file() && runtime.join("lib/wine").is_dir(),
        "invalid runtime"
    );
    let exe = Exe::open(Path::new(&args[1]))?;

    let mut cmd = Command::new("/usr/bin/docker");
    ensure!(
        !runtime.as_os_str().as_encoded_bytes().contains(&b','),
        "invalid runtime path"
    );
    ensure!(
        runtime.join("bin/wineserver").is_file(),
        "missing wineserver"
    );
    cmd.env_clear()
        .env("PATH", "/usr/bin:/bin")
        .env("HOME", "/nonexistent")
        .stdin(Stdio::from(exe.file))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .args([
            "--host",
            "unix:///var/run/docker.sock",
            "run",
            "--pull=never",
            "--rm",
            "-i",
            "--network=none",
            "--ipc=private",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=512",
            "--tmpfs",
            "/tmp:rw,exec,nosuid,nodev,size=2g,mode=1777",
            "--user",
        ])
        .arg(format!("{}:{}", unsafe { libc::getuid() }, unsafe {
            libc::getgid()
        }))
        .arg("--mount")
        .arg(format!(
            "type=bind,src={},dst=/runtime,readonly",
            runtime
                .to_str()
                .ok_or_else(|| anyhow::anyhow!("UTF8 runtime required"))?
        ));
    for (k, v) in [
        ("PATH", "/usr/bin"),
        ("HOME", "/tmp/home"),
        ("XDG_RUNTIME_DIR", "/tmp/xdg"),
        ("DISPLAY", ":77"),
        ("WINE_GRAPHICS_DRIVER", "x11"),
        ("WINEARCH", "wow64"),
        ("WINEPREFIX", "/tmp/prefix"),
        ("WINELOADER", "/runtime/bin/wine"),
        ("WINESERVER", "/runtime/bin/wineserver"),
        ("WINEDEBUG", "-all"),
        ("WINEDLLOVERRIDES", "mscoree,mshtml="),
    ] {
        cmd.arg("--env").arg(format!("{k}={v}"));
    }
    cmd.args(["caskport-isolated:59", "/bin/sh", "-c", START, "isolated"])
        .args(&args[2..]);
    let out = cmd.output()?;
    ensure!(
        out.status.success(),
        "isolated {:?}: {:?}",
        out.status,
        String::from_utf8_lossy(&out.stderr[..out.stderr.len().min(1024)])
    );
    println!("{:?}", String::from_utf8_lossy(&out.stdout));
    Ok(())
}
