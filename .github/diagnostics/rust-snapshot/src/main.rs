use tokio::sync::mpsc;
mod broker;
mod isolated;
mod portal;
mod scope;

use anyhow::{bail, ensure, Context, Result};
use broker::{Armed, Process};
use scope::Exe;
use std::{
    env,
    io::{self, BufRead, IsTerminal},
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    time::{Duration, Instant},
};
fn foreground() -> bool {
    unsafe { libc::tcgetpgrp(0) == libc::getpgrp() }
}


fn require_tty() -> Result<()> {
    ensure!(
        io::stdin().is_terminal() && io::stderr().is_terminal(),
        "端末から本人が操作してください"
    );
    Ok(())
}
fn confirmation(expected: &str) -> Result<()> {
    require_tty()?;
    let mut answer = String::new();
    io::stdin().read_line(&mut answer)?;
    ensure!(answer.trim_end() == expected, "取り消しました");
    Ok(())
}
struct Running(Child);
impl Drop for Running {
    fn drop(&mut self) {
        if matches!(self.0.try_wait(), Ok(None)) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
}
fn wine(runtime: &Path, prefix: &Path) -> Result<(PathBuf, Command)> {
    let runtime = runtime.canonicalize()?;
    let prefix = prefix.canonicalize()?;
    ensure!(
        prefix.join("system.reg").is_file(),
        "初期化済み専用 wow64 prefix が必要です"
    );
    let loader = runtime.join("bin/wine");
    let server = runtime.join("bin/wineserver");
    ensure!(
        loader.is_file() && server.is_file(),
        "展開済み Wine runtime が必要です"
    );
    let mut command = Command::new(&loader);
    command
        .env_remove("CP_FRAME_ONCE")
        .env_remove("WINEDLLPATH")
        .env("WINEARCH", "wow64")
        .env("WINEPREFIX", &prefix)
        .env("WINELOADER", &loader)
        .env("WINESERVER", server);
    Ok((loader, command))
}

async fn launch(args: &[String], mode: u8) -> Result<()> {
    ensure!(
        args.len() >= (if mode == 0 { 3 } else { 5 }),
        "引数が足りません"
    );
    let (loader, mut command) = wine(Path::new(&args[0]), Path::new(&args[1]))?;
    if mode == 0 {
        let status = command.arg(&args[2]).args(&args[3..]).status()?;
        ensure!(status.success(), "Wine exit {status}");
        return Ok(());
    }
    require_tty()?;
    ensure!(
        env::var_os("WAYLAND_DISPLAY").is_some_and(|value| !value.is_empty())
            && env::var_os("DISPLAY").is_none(),
        "env -u DISPLAY で Wayland セッションから起動してください"
    );
    if mode == 3 {
        ensure!(foreground(), "互換モードには前面の制御端末が必要です");
    }
    let width = args[3].parse::<u32>()?;
    let height = args[4].parse::<u32>()?;
    ensure!(
        (1..=8192).contains(&width) && (1..=8192).contains(&height) && width * height <= 16_777_216,
        "画面サイズが上限を超えています"
    );
    let exe = Exe::open(Path::new(&args[2]))?;
    exe.enrolled()?;
    portal::check().await?;

    eprintln!(
        "対象 {:?}。KDE が画像フォルダに PNG を保存する場合があります。",
        exe.path
    );
    if mode == 1 {
        eprintln!("1回撮影して起動する場合は CAPTURE を入力");
        confirmation("CAPTURE")?;
    } else {
        eprintln!(
            "互換モードは非推奨です。120秒以内に限り c + Enter で1回撮影。q + Enter で停止。"
        );
        eprintln!("互換モードで起動する場合は COMPAT を入力");
        confirmation("COMPAT")?;
    }

    let mut armed = if mode == 1 {
        let frame = tokio::select! {
            result=portal::capture(width,height)=>result,
            _=tokio::signal::ctrl_c()=>bail!("取り消しました"),
        };
        match frame {
            Ok(frame) => Some(Armed::new(frame, Duration::from_secs(25))?),
            Err(err) => {
                eprintln!("撮影を取得できませんでした ({err})。通常経路で起動します。");
                None
            }
        }
    } else {
        None
    };
    let start = Instant::now();
    let app = exe.wine_argument();
    command
        .current_dir(exe.path.parent().context("missing EXE directory")?)
        .arg(app)
        .args(&args[5..])
        .stdin(Stdio::null());
    if armed.is_some() || mode == 3 {
        command.env("CP_FRAME_ONCE", std::process::id().to_string());
    }
    let mut child = Running(command.spawn()?);
    let mut process = Process::new(child.0.id(), &loader, &exe.file)?;
    let (key_tx, mut keys) = mpsc::channel::<String>(1);
    if mode == 3 {
        std::thread::spawn(move || {
            for line in io::stdin().lock().lines() {
                let Ok(line) = line else { break };
                let quit = line.trim() == "q";
                if key_tx.blocking_send(line).is_err() { break; }
                if quit {
                    break;
                }
            }
        });
        eprintln!("互換モード有効 120秒。c + Enter で撮影。q + Enter で停止。");
    }
    let mut enabled = mode == 3;
    let deadline = tokio::time::sleep_until(tokio::time::Instant::from_std(
        start + Duration::from_secs(120),
    ));
    let mut tick = tokio::time::interval(Duration::from_millis(3));
    let interrupt = tokio::signal::ctrl_c();
    tokio::pin!(interrupt, deadline);
    let mut pending = None;
    let mut next_capture = Instant::now();
    loop {
        if enabled && !foreground() {
            enabled = false;
            armed = None;
            pending = None;
            keys.close();
            eprintln!("互換モード停止。端末が前面にありません。");
        }
        tokio::select! {
            biased;
            _=&mut interrupt=>bail!("中止しました"),
            _=&mut deadline,if enabled=>{
                enabled=false;
                keys.close();
                pending=None;
                armed=None;
                eprintln!("互換モードは制限時間に達しました。");
            },
            key=keys.recv(),if enabled=>match key.as_deref().map(str::trim) {
                Some("q")|None=>{
                    enabled=false;
                    keys.close();
                    pending=None;
                    armed=None;
                    eprintln!("互換モード停止。アプリ終了まで待機します。");
                }
                Some("c") if foreground() && child.0.try_wait()?.is_none() && pending.is_none() && Instant::now()>=next_capture=>{
                    armed=None;
                    pending=Some(Box::pin(portal::capture(width,height)));
                }
                _=>(),
            },
            result=async {pending.as_mut().unwrap().await},if pending.is_some()=>{
                pending=None;
                next_capture=Instant::now()+Duration::from_millis(1100);
                match result {
                    Ok(frame)=>{
                        armed=Some(Armed::new(frame,Duration::from_secs(2))?);
                        eprintln!("画像を2秒間準備しました。次の対象コピーが1回だけ取得できます。");
                    }
                    Err(err)=>eprintln!("撮影を取得できませんでした ({err})。"),
                }
            }
            _=tick.tick()=>{
                if let Some(status)=child.0.try_wait()? {
                    ensure!(status.success(),"Wine exit {status}");
                    return Ok(())
                }
                if mode == 3 && (!enabled || !foreground() || start.elapsed() >= Duration::from_secs(120)) {
                    armed = None;
                    continue;
                }
                if let Some(frame)=&armed {
                    match frame.serve(&mut process) {
                        Ok(false)=>(),
                        Ok(true)=>armed=None,
                        Err(err)=>{eprintln!("画像を破棄しました ({err})。");armed=None}
                    }
                }
            }
        }
    }
}
#[tokio::main(flavor = "current_thread")]
async fn main() -> Result<()> {
    ensure!(
        unsafe { libc::geteuid() } != 0,
        "一般ユーザーで起動してください"
    );
    let args: Vec<String> = env::args().skip(1).collect();
    match args.first().map(String::as_str) {
        Some("install-identity") if args.len() == 1 => scope::install_identity(),
        Some("check") if args.len() == 1 => {
            portal::check().await?;
            println!("{} ({}) Screenshot v2+。撮影なし。", scope::NAME, scope::ID);
            Ok(())
        }
        Some("enroll") if args.len() == 2 => {
            require_tty()?;
            Exe::open(Path::new(&args[1]))?.enroll()
        }
        Some("launch") => launch(&args[1..], 0).await,
        Some("snapshot") => launch(&args[1..], 1).await,
        Some("compat") => launch(&args[1..], 3).await,
        Some("isolated") => isolated::run(&args[1..], false),
        Some("desktop") => isolated::run(&args[1..], true),
        _ => {
            println!("CaskPort Wine Snapshot (default OFF)\n  desktop RUNTIME EXE [ARGS]\n  isolated RUNTIME EXE [ARGS] (headless)\n  install-identity\n  check\n  enroll EXE\n  launch RUNTIME PREFIX EXE [ARGS]\n  snapshot RUNTIME PREFIX EXE WIDTH HEIGHT [ARGS]\n  compat RUNTIME PREFIX EXE WIDTH HEIGHT [ARGS]");
            Ok(())
        }
    }
}
