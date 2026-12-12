use anyhow::{ensure, Context, Result};
use sha2::{Digest, Sha256};
use std::{
    env,
    fs::{self, File, OpenOptions},
    io::{self, Seek, SeekFrom, Write},
    os::{
        fd::{AsRawFd, FromRawFd},
        unix::{
            ffi::OsStrExt,
            fs::{MetadataExt, OpenOptionsExt},
        },
    },
    path::{Path, PathBuf},
};

pub const ID: &str = "io.github.CaskPort.WineSnapshotRust";
pub const NAME: &str = "CaskPort Wine Snapshot";
pub fn location(var: &str, default: &str) -> Result<PathBuf> {
    let path = match env::var_os(var).filter(|v| !v.is_empty()) {
        Some(value) => PathBuf::from(value),
        None => PathBuf::from(env::var_os("HOME").context("HOME required")?).join(default),
    };
    ensure!(path.is_absolute(), "absolute XDG path required");
    Ok(path)
}
pub fn owned_file(path: &Path) -> Result<File> {
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
        .open(path)?;
    let info = file.metadata()?;
    ensure!(
        info.is_file() && info.uid() == unsafe { libc::getuid() } && info.mode() & 0o022 == 0,
        "expected an owned regular file without group/other write permission"
    );
    Ok(file)
}
pub fn memfd(label: &std::ffi::CStr) -> Result<File> {
    let fd =
        unsafe { libc::memfd_create(label.as_ptr(), libc::MFD_CLOEXEC | libc::MFD_ALLOW_SEALING) };
    ensure!(fd >= 0, "memfd_create: {}", io::Error::last_os_error());
    Ok(unsafe { File::from_raw_fd(fd) })
}
pub fn seal(file: &File) -> Result<()> {
    let flags = libc::F_SEAL_SEAL | libc::F_SEAL_WRITE | libc::F_SEAL_GROW | libc::F_SEAL_SHRINK;
    ensure!(
        unsafe { libc::fcntl(file.as_raw_fd(), libc::F_ADD_SEALS, flags) } == 0,
        "seal: {}",
        io::Error::last_os_error()
    );
    Ok(())
}
pub struct Exe {
    pub path: PathBuf,
    pub file: File,
    hash: String,
}
impl Exe {
    pub fn open(path: &Path) -> Result<Self> {
        let path = path.canonicalize()?;
        let mut source = owned_file(&path)?;
        ensure!(
            path.extension()
                .is_some_and(|ext| ext.eq_ignore_ascii_case("exe")),
            "choose a local EXE"
        );
        let mut file = memfd(c"caskport-pe")?;
        let mut hasher = Sha256::new();
        let mut size = 0;
        let mut buf = [0; 65536];
        use std::io::Read;
        loop {
            let n = source.read(&mut buf)?;
            if n == 0 {
                break;
            }
            if size == 0 {
                ensure!(n >= 2 && &buf[..2] == b"MZ", "missing PE signature");
            }
            size += n;
            ensure!(size <= 512 * 1024 * 1024, "EXE exceeds 512 MiB");
            hasher.update(&buf[..n]);
            file.write_all(&buf[..n])?;
        }
        ensure!(size > 0, "empty EXE");
        seal(&file)?;
        file.seek(SeekFrom::Start(0))?;
        Ok(Self {
            path,
            file,
            hash: hex::encode(hasher.finalize()),
        })
    }
    fn record(&self) -> Result<(PathBuf, String)> {
        let mut folder = location("XDG_CONFIG_HOME", ".config")?.join(ID);
        fs::DirBuilder::new().recursive(true).create(&folder)?;
        folder = folder.canonicalize()?;
        let path_bytes = self.path.as_os_str().as_bytes();
        let target = folder.join(hex::encode(Sha256::digest(path_bytes)));
        Ok((
            target,
            format!("{}\n{}\n", hex::encode(path_bytes), self.hash),
        ))
    }
    pub fn enrolled(&self) -> Result<()> {
        let (record, expected) = self.record()?;
        let mut file = owned_file(&record).context("この EXE を enroll してください")?;
        use std::io::Read;
        let mut contents = String::new();
        (&mut file)
            .take(expected.len() as u64 + 1)
            .read_to_string(&mut contents)?;
        ensure!(
            contents == expected,
            "EXE のパスまたは SHA-256 が変わりました。再登録してください"
        );
        Ok(())
    }
    pub fn enroll(&self) -> Result<()> {
        let (record, contents) = self.record()?;
        let mut answer = String::new();
        eprintln!(
            "登録対象 {:?}\nSHA-256 {}\n登録する場合は YES を入力",
            self.path, self.hash
        );
        io::stdin().read_line(&mut answer)?;
        ensure!(answer.trim_end() == "YES", "登録を取り消しました");
        let temp = record.with_extension(format!("{}.tmp", std::process::id()));
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&temp)?;
        if let Err(error) = file
            .write_all(contents.as_bytes())
            .and_then(|_| fs::rename(&temp, &record))
        {
            let _ = fs::remove_file(temp);
            return Err(error.into());
        }
        Ok(())
    }
    pub fn wine_argument(&self) -> String {
        format!(
            "Z:\\proc\\{}\\fd\\{}",
            std::process::id(),
            self.file.as_raw_fd()
        )
    }
}

pub fn desktop_text() -> Result<String> {
    let path = env::current_exe()?;
    let path = path.to_str().context("UTF-8 installation path required")?;
    ensure!(
        path.starts_with('/')
            && path
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b"/._-".contains(&b)),
        "install into an absolute path without spaces or punctuation"
    );
    Ok(format!("[Desktop Entry]\nType=Application\nName={NAME}\nExec={path} check\nTerminal=true\nCategories=Utility;\n"))
}
pub fn desktop_path() -> Result<PathBuf> {
    Ok(location("XDG_DATA_HOME", ".local/share")?
        .join("applications")
        .join(format!("{ID}.desktop")))
}
pub fn install_identity() -> Result<()> {
    let path = desktop_path()?;
    fs::create_dir_all(path.parent().unwrap())?;
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o644)
        .open(path)?;
    file.write_all(desktop_text()?.as_bytes())?;
    verify_identity()
}
pub fn verify_identity() -> Result<()> {
    use std::io::Read;
    let path = desktop_path()?;
    let expected = desktop_text()?;
    let mut actual = String::new();
    owned_file(&path)?.take(4096).read_to_string(&mut actual)?;
    ensure!(actual == expected, "desktop entry changed or ambiguous");
    let data_dirs = env::var_os("XDG_DATA_DIRS")
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| "/usr/local/share:/usr/share".into());
    for dir in env::split_paths(&data_dirs) {
        let candidate = dir.join("applications").join(path.file_name().unwrap());
        if fs::symlink_metadata(&candidate).is_ok() {
            ensure!(
                candidate.canonicalize()? == path.canonicalize()?,
                "duplicate desktop ID"
            );
        }
    }
    Ok(())
}
