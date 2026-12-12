use anyhow::{ensure, Context, Result};
use futures_util::StreamExt;
use std::{
    collections::HashMap,
    fs::File,
    io::Write,
    time::{Duration, SystemTime},
};
use zbus::zvariant::{OwnedObjectPath, OwnedValue, Value};
use zbus::{message::Type, Connection, MatchRule, MessageStream, Proxy};

use crate::scope::{memfd, owned_file, seal, ID};
const SERVICE: &str = "org.freedesktop.portal.Desktop";
const BASE: &str = "/org/freedesktop/portal/desktop";
const SHOT: &str = "org.freedesktop.portal.Screenshot";
const REQUEST: &str = "org.freedesktop.portal.Request";

struct Portal {
    connection: Connection,
    owner: String,
}
impl Portal {
    async fn registered() -> Result<Self> {
        crate::scope::verify_identity()?;
        let connection = Connection::session().await?;
        let registry = Proxy::new(
            &connection,
            SERVICE,
            BASE,
            "org.freedesktop.host.portal.Registry",
        )
        .await?;
        let message = registry
            .call_method("Register", &(ID, HashMap::<&str, Value<'_>>::new()))
            .await?;
        ensure!(
            message.body().signature().is_none_or(|sig| sig.as_str().is_empty()) && message.body().is_empty(),
            "unexpected registry reply"
        );
        let header = message.header();
        let owner = header
            .sender()
            .context("missing registry owner")?
            .as_str()
            .to_owned();
        let portal = Self { connection, owner };
        portal.verify_owner().await?;
        let properties = Proxy::new(
            &portal.connection,
            portal.owner.as_str(),
            BASE,
            "org.freedesktop.DBus.Properties",
        )
        .await?;
        let version: OwnedValue = properties.call("Get", &(SHOT, "version")).await?;
        ensure!(u32::try_from(version)? >= 2, "Screenshot v2 required");
        Ok(portal)
    }
    async fn verify_owner(&self) -> Result<()> {
        let bus = zbus::fdo::DBusProxy::new(&self.connection).await?;
        let owner = bus.get_name_owner(SERVICE.try_into()?).await?;
        ensure!(owner.as_str() == self.owner, "portal owner changed");
        Ok(())
    }
    async fn screenshot(&self) -> Result<(String, SystemTime)> {
        let unique = self
            .connection
            .unique_name()
            .context("missing D-Bus unique name")?;
        let mut random = [0u8; 16];
        use std::io::Read;
        File::open("/dev/urandom")?.read_exact(&mut random)?;
        let token = format!("cp{}", hex::encode(random));
        let path = format!(
            "{BASE}/request/{}/{}",
            unique.as_str().trim_start_matches(':').replace('.', "_"),
            token
        );
        let rule = MatchRule::builder()
            .msg_type(Type::Signal)
            .sender(self.owner.as_str())?
            .interface(REQUEST)?
            .member("Response")?
            .path(path.as_str())?
            .build();
        let mut signals = MessageStream::for_match_rule(rule, &self.connection, Some(4)).await?;
        let shot = Proxy::new(&self.connection, self.owner.as_str(), BASE, SHOT).await?;
        let mut options = HashMap::new();
        options.insert("handle_token", Value::from(token.as_str()));
        options.insert("interactive", Value::from(false));
        options.insert("modal", Value::from(true));
        self.verify_owner().await?;
        let since = SystemTime::now();
        let result = tokio::time::timeout(Duration::from_secs(45), async {
            let handle: OwnedObjectPath = shot.call("Screenshot", &("", options)).await?;
            ensure!(handle.as_str() == path, "unexpected request handle");
            let response = signals.next().await.context("portal disconnected")??;
            let response_header = response.header();
            ensure!(
                response_header
                    .sender()
                    .is_some_and(|s| s.as_str() == self.owner)
                    && response_header.path().is_some_and(|p| p.as_str() == path),
                "unexpected screenshot response"
            );
            let (status, mut values): (u32, HashMap<String, OwnedValue>) =
                response.body().deserialize()?;
            ensure!(status == 0, "portal declined or cancelled ({status})");
            self.verify_owner().await?;
            Ok((
                String::try_from(values.remove("uri").context("missing screenshot URI")?)?,
                since,
            ))
        })
        .await;
        match result {
            Ok(Ok(frame)) => Ok(frame),
            other => {
                let _ = tokio::time::timeout(Duration::from_millis(300), async {
                    let request = Proxy::new(
                        &self.connection,
                        self.owner.as_str(),
                        path.as_str(),
                        REQUEST,
                    )
                    .await?;
                    request.call::<_, _, ()>("Close", &()).await
                })
                .await;
                other.context("portal timed out")?
            }
        }
    }
}

pub async fn check() -> Result<()> {
    tokio::time::timeout(Duration::from_secs(7), Portal::registered()).await??;
    Ok(())
}
pub async fn capture(width: u32, height: u32) -> Result<File> {
    let portal = tokio::time::timeout(Duration::from_secs(7), Portal::registered()).await??;
    let (uri, since) = portal.screenshot().await?;
    tokio::task::spawn_blocking(move || decode(&uri, since, width, height)).await?
}
fn decode(uri: &str, since: SystemTime, width: u32, height: u32) -> Result<File> {
    let url = url::Url::parse(uri)?;
    ensure!(
        url.scheme() == "file"
            && url.host().is_none()
            && url.query().is_none()
            && url.fragment().is_none(),
        "local PNG required"
    );
    let path = url
        .to_file_path()
        .map_err(|_| anyhow::anyhow!("invalid PNG path"))?;
    ensure!(path.extension().is_some_and(|p| p == "png"), "PNG required");
    let file = owned_file(&path)?;
    let metadata = file.metadata()?;
    use std::os::unix::fs::MetadataExt;
    ensure!(
        metadata.nlink() == 1
            && metadata.len() <= 80 * 1024 * 1024
            && metadata.modified()? >= since,
        "stale or unsupported PNG file"
    );
    let mut decoder = png::Decoder::new(file);
    decoder.set_limits(png::Limits {
        bytes: 80 * 1024 * 1024,
    });
    let mut reader = decoder.read_info()?;
    let info = reader.info();
    ensure!(
        info.width == width && info.height == height && info.animation_control.is_none(),
        "PNG dimensions do not match requested display"
    );
    let channels = match (info.color_type, info.bit_depth) {
        (png::ColorType::Rgb, png::BitDepth::Eight) => 3,
        (png::ColorType::Rgba, png::BitDepth::Eight) => 4,
        _ => anyhow::bail!("expected 8-bit RGB(A) PNG"),
    };
    let mut pixels = vec![0; reader.output_buffer_size()];
    let output = reader.next_frame(&mut pixels)?;
    reader.finish()?;
    let final_metadata = std::fs::symlink_metadata(&path)?;
    ensure!(
        final_metadata.dev() == metadata.dev()
            && final_metadata.ino() == metadata.ino()
            && final_metadata.ctime() == metadata.ctime()
            && final_metadata.ctime_nsec() == metadata.ctime_nsec(),
        "PNG changed during decoding"
    );
    let mut frame = memfd(c"caskport-frame")?;
    frame.write_all(b"CPF1")?;
    for value in [width, height, 4 * width] {
        frame.write_all(&value.to_le_bytes())?;
    }
    let mut row = Vec::with_capacity(width as usize * 4);
    for line in pixels[..output.buffer_size()].chunks_exact(width as usize * channels) {
        row.clear();
        for p in line.chunks_exact(channels) {
            ensure!(
                channels == 3 || p[3] == 255,
                "transparent input is unsupported"
            );
            row.extend_from_slice(&[p[2], p[1], p[0], 0]);
        }
        frame.write_all(&row)?;
    }
    seal(&frame)?;
    Ok(frame)
}
