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
python3 -c '
import socket,os
for address in ("\0/tmp/.X11-unix/X89","\0cp-sibling-test","/tmp/cp-outside"):
    with socket.socket(socket.AF_UNIX) as s:
        if not s.connect_ex(address): raise SystemExit(70)
assert not any(k in os.environ for k in ("DBUS_SESSION_BUS_ADDRESS","WAYLAND_DISPLAY","CP_FRAME_ONCE"))
'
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
    let fd = exe.file.as_raw_fd();
    let mut cmd = Command::new("/usr/bin/bwrap");
    cmd.env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .args([
            "--die-with-parent",
            "--new-session",
            "--unshare-user",
            "--unshare-pid",
            "--unshare-net",
            "--unshare-ipc",
            "--unshare-uts",
            "--cap-drop",
            "ALL",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--dir",
            "/run",
            "--dir",
            "/etc",
            "--dir",
            "/home",
        ]);
    for dir in [
        "/usr/bin",
        "/usr/lib",
        "/usr/share/X11",
        "/usr/share/fonts",
        "/etc/fonts",
        "/etc/alternatives",
    ] {
        cmd.args(["--ro-bind", dir, dir]);
    }
    for dir in ["bin", "lib", "lib64"] {
        cmd.args(["--symlink", &format!("usr/{dir}"), &format!("/{dir}")]);
    }
    cmd.args(["--ro-bind", "/usr/lib64", "/usr/lib64", "--ro-bind"])
        .arg(runtime)
        .arg("/runtime")
        .args([
            "--ro-bind-data",
            &fd.to_string(),
            "/tmp/client.exe",
            "--chdir",
            "/tmp",
        ]);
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
        cmd.args(["--setenv", k, v]);
    }
    cmd.args(["--", "/bin/sh", "-c", START, "isolated"])
        .args(&args[2..]);
    unsafe {
        cmd.pre_exec(move || {
            if libc::fcntl(fd, libc::F_SETFD, 0) < 0 {
                return Err(std::io::Error::last_os_error());
            }
            Ok(())
        });
    }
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
