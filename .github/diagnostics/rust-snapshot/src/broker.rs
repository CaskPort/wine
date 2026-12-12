use anyhow::{ensure, Result};
use std::{
    fs::{self, File},
    io::{Read, Seek, SeekFrom},
    mem,
    os::{
        fd::{AsRawFd, FromRawFd},
        linux::net::SocketAddrExt,
        unix::{
            fs::MetadataExt,
            net::{SocketAddr, UnixListener, UnixStream},
        },
    },
    path::Path,
    time::{Duration, Instant},
};

pub struct Process {
    id: u32,
    pidfd: File,
    allowed: Vec<(u64, u64)>,
    maps: Option<File>,
    pe: (u64, u64),
}
fn inode(m: &fs::Metadata) -> (u64, u64) {
    (m.dev(), m.ino())
}
impl Process {
    pub fn new(id: u32, wine: &Path, pe: &File) -> Result<Self> {
        let fd = unsafe { libc::syscall(libc::SYS_pidfd_open, id, 0) };
        ensure!(fd >= 0, "pidfd_open failed");
        let pidfd = unsafe { File::from_raw_fd(fd as i32) };
        let mut allowed = vec![inode(&fs::metadata(wine)?)];
        if let Some(runtime)=wine.parent().and_then(Path::parent) {
            for path in ["lib/wine/x86_64-unix/wine-preloader","lib64/wine/x86_64-unix/wine-preloader","lib/wine/x86_64-unix/wine"] {
                if let Ok(meta)=fs::metadata(runtime.join(path)){allowed.push(inode(&meta));}
            }
        }
        if let Ok(meta) = fs::metadata(wine.with_file_name("wine-preloader")) {
            allowed.push(inode(&meta));
        }
        Ok(Self {
            id,
            pidfd,
            allowed,
            maps: None,
            pe: inode(&pe.metadata()?),
        })
    }
    fn accept(&mut self, peer: libc::ucred) -> Result<()> {
        ensure!(
            peer.pid > 0 && peer.pid as u32 == self.id && peer.uid == unsafe { libc::getuid() },
            "unrelated peer"
        );
        let mut pfd = libc::pollfd {
            fd: self.pidfd.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        ensure!(
            unsafe { libc::poll(&mut pfd, 1, 0) } == 0,
            "child has exited"
        );
        let proc = format!("/proc/{}", self.id);
        let exe = inode(&fs::metadata(format!("{proc}/exe"))?);
        ensure!(self.allowed.contains(&exe), "unexpected executable {:?}",fs::read_link(format!("{proc}/exe")));
        if self.maps.is_none() {
            self.maps = Some(File::open(format!("{proc}/maps"))?);
        }
        let maps = self.maps.as_mut().unwrap();
        maps.seek(SeekFrom::Start(0))?;
        let mut table = String::new();
        maps.take(2 << 20).read_to_string(&mut table)?;
        let (dev, ino) = self.pe;
        let device = format!("{:02x}:{:02x}", libc::major(dev), libc::minor(dev));
        ensure!(
            table.lines().any(|line| {
                let mut fields = line.split_ascii_whitespace();
                let permissions = fields.nth(1);
                let mapping_device = fields.nth(1);
                let mapping_inode = fields.next().and_then(|field| field.parse::<u64>().ok());
                permissions.is_some_and(|value| value.as_bytes().get(2) == Some(&b'x'))
                    && mapping_device == Some(device.as_str())
                    && mapping_inode == Some(ino)
            }),
            "selected sealed PE is absent from pinned address space"
        );
        Ok(())
    }
}
pub struct Armed {
    listener: UnixListener,
    frame: File,
    until: Instant,
}
impl Armed {
    pub fn new(frame: File, lifetime: Duration) -> Result<Self> {
        let name = format!("cp-client-{}", std::process::id());
        let address = SocketAddr::from_abstract_name(name.as_bytes())?;
        let listener = UnixListener::bind_addr(&address)?;
        listener.set_nonblocking(true)?;
        Ok(Self {
            listener,
            frame,
            until: Instant::now() + lifetime,
        })
    }
    pub fn serve(&self, process: &mut Process) -> Result<bool> {
        if Instant::now() >= self.until {
            return Ok(true);
        }
        let (stream, _) = match self.listener.accept() {
            Ok(pair) => pair,
            Err(err) if err.kind() == std::io::ErrorKind::WouldBlock => return Ok(false),
            Err(err) => return Err(err.into()),
        };
        if let Err(err)=process.accept(credentials(&stream)?) { eprintln!("peer rejected {err}");
            return Ok(false);
        }
        if Instant::now() >= self.until {
            return Ok(true);
        }
        stream.set_nonblocking(true)?;
        send(&stream, &self.frame)?;
        eprintln!("画像FDを送信しました (PID {})", process.id);
        Ok(true)
    }
}
fn credentials(stream: &UnixStream) -> Result<libc::ucred> {
    let mut peer: libc::ucred = unsafe { mem::zeroed() };
    let mut size = mem::size_of_val(&peer) as libc::socklen_t;
    ensure!(
        unsafe {
            libc::getsockopt(
                stream.as_raw_fd(),
                libc::SOL_SOCKET,
                libc::SO_PEERCRED,
                (&mut peer as *mut libc::ucred).cast(),
                &mut size,
            )
        } == 0
            && size as usize == mem::size_of_val(&peer),
        "SO_PEERCRED failed"
    );
    Ok(peer)
}
fn send(stream: &UnixStream, file: &File) -> Result<()> {
    let mut byte = b'F';
    let mut iov = libc::iovec {
        iov_base: (&mut byte as *mut u8).cast(),
        iov_len: 1,
    };
    let mut control = [0usize; 8];
    let mut message: libc::msghdr = unsafe { mem::zeroed() };
    message.msg_iov = &mut iov;
    message.msg_iovlen = 1;
    message.msg_control = control.as_mut_ptr().cast();
    unsafe {
        message.msg_controllen = libc::CMSG_SPACE(mem::size_of::<i32>() as u32) as usize;
        let header = libc::CMSG_FIRSTHDR(&message);
        (*header).cmsg_len = libc::CMSG_LEN(mem::size_of::<i32>() as u32) as usize;
        (*header).cmsg_level = libc::SOL_SOCKET;
        (*header).cmsg_type = libc::SCM_RIGHTS;
        libc::CMSG_DATA(header)
            .cast::<i32>()
            .write(file.as_raw_fd());
        ensure!(
            libc::sendmsg(
                stream.as_raw_fd(),
                &message,
                libc::MSG_DONTWAIT | libc::MSG_NOSIGNAL
            ) == 1,
            "failed to send frame: {}",
            std::io::Error::last_os_error()
        );
    }
    Ok(())
}
