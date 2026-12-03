//! Robot preference single-source-of-truth (SSOT).
//!
//! Persists operator preferences to one JSON file with atomic writes, exposes a
//! process-wide store, and provides pure helpers consumed by the control and
//! camera paths. Loading never panics: missing or invalid files fall back to the
//! built-in defaults and are logged as warnings.
//!
//! 机器人偏好单一真源（SSOT）。以原子写入把操作员偏好持久化到单个 JSON 文件，
//! 暴露进程级存储，并提供控制与相机链路使用的纯函数。加载永不 panic：文件缺失
//! 或非法时回退内置默认值并记录告警。

use std::path::{Path, PathBuf};
use std::sync::{OnceLock, RwLock};

use serde::{Deserialize, Serialize};

/// Default camera rotation in degrees (corrects the inverted camera mounting).
/// 相机默认旋转角度（纠正倒装相机安装）。
pub const DEFAULT_ROTATION_DEG: u16 = 180;
/// Default externally-facing Caddy web port; Web-Next itself listens on 8088.
/// 默认 Caddy 对外服务端口；Web-Next 自身固定监听 8088。
pub const DEFAULT_WEB_PORT: u16 = 8443;
/// Default preference file path, overridable via `IIR_PREFS_FILE`.
/// 默认偏好文件路径，可用 `IIR_PREFS_FILE` 覆盖。
const DEFAULT_PREFS_FILE: &str = "/opt/iir/shared/state/robot_prefs.json";

/// Persisted robot preferences. Field names align with the JSON on disk.
/// 持久化的机器人偏好，字段名与磁盘 JSON 一致。
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq)]
pub struct Prefs {
    pub manual_steer_invert: bool,
    pub camera_rotation_deg: u16,
    pub rtsp_publish_url: String,
    pub web_port: u16,
    pub force_https: bool,
}

impl Default for Prefs {
    fn default() -> Self {
        Prefs {
            manual_steer_invert: false,
            camera_rotation_deg: DEFAULT_ROTATION_DEG,
            rtsp_publish_url: String::new(),
            web_port: DEFAULT_WEB_PORT,
            force_https: true,
        }
    }
}

/// Partial update; missing fields are left unchanged.
/// 部分更新；缺省字段保持不变。
#[derive(Deserialize)]
pub struct PrefsPatch {
    pub manual_steer_invert: Option<bool>,
    pub camera_rotation_deg: Option<u16>,
    pub rtsp_publish_url: Option<String>,
    pub web_port: Option<u16>,
    pub force_https: Option<bool>,
}

/// In-memory snapshot backed by an atomic on-disk file.
/// 由原子落盘文件支撑的内存快照。
pub struct PrefsStore {
    path: PathBuf,
    prefs: RwLock<Prefs>,
}

impl PrefsStore {
    /// Load from `path` or fall back to defaults; never panics.
    /// 从 `path` 加载或回退默认值；永不 panic。
    pub fn new(path: PathBuf) -> Self {
        let prefs = Self::load_or_default(&path);
        PrefsStore {
            path,
            prefs: RwLock::new(prefs),
        }
    }

    fn load_or_default(path: &Path) -> Prefs {
        match std::fs::read_to_string(path) {
            Ok(text) => match serde_json::from_str::<Prefs>(&text) {
                Ok(prefs) if validate(&prefs).is_ok() => prefs,
                Ok(_) => {
                    crate::log_warn!("robot_prefs 字段非法，回退默认值：{}", path.display());
                    Prefs::default()
                }
                Err(e) => {
                    crate::log_warn!("robot_prefs 解析失败，回退默认值：{} ({e})", path.display());
                    Prefs::default()
                }
            },
            Err(_) => Prefs::default(),
        }
    }

    /// Return a clone of the current preferences (never fails).
    /// 返回当前偏好的克隆（永不失败）。
    pub fn snapshot(&self) -> Prefs {
        self.prefs
            .read()
            .expect("prefs lock poisoned")
            .clone()
    }

    /// Apply a validated patch atomically; on any error nothing changes on disk
    /// or in memory.
    /// 原子应用校验后的补丁；任何错误时磁盘与内存均不变。
    pub fn update(&self, patch: PrefsPatch) -> Result<Prefs, String> {
        let mut guard = self
            .prefs
            .write()
            .map_err(|_| "prefs_poisoned".to_string())?;
        let mut next = guard.clone();
        if let Some(v) = patch.manual_steer_invert {
            next.manual_steer_invert = v;
        }
        if let Some(v) = patch.camera_rotation_deg {
            next.camera_rotation_deg = v;
        }
        if let Some(v) = patch.rtsp_publish_url {
            next.rtsp_publish_url = v;
        }
        if let Some(v) = patch.web_port {
            next.web_port = v;
        }
        if let Some(v) = patch.force_https {
            next.force_https = v;
        }
        validate(&next)?;
        let json = serde_json::to_string_pretty(&next).map_err(|_| "serialize_failed".to_string())?;
        write_atomic(&self.path, &json)?;
        *guard = next.clone();
        Ok(next)
    }
}

/// Access the process-wide preference store, lazily initialized once.
/// 访问进程级偏好存储，惰性初始化一次。
pub fn global() -> &'static PrefsStore {
    static STORE: OnceLock<PrefsStore> = OnceLock::new();
    STORE.get_or_init(|| {
        let path = std::env::var("IIR_PREFS_FILE")
            .ok()
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(DEFAULT_PREFS_FILE));
        PrefsStore::new(path)
    })
}

/// Pure steering mirror: negate `wz` when `invert` is true.
/// 纯转向镜像：`invert` 为真时对 `wz` 取反。
pub fn steer_wz(wz: f64, invert: bool) -> f64 {
    if invert { -wz } else { wz }
}

/// Validate all preference fields, returning a stable error code on failure.
/// 校验全部偏好字段，失败时返回稳定的错误码。
fn validate(prefs: &Prefs) -> Result<(), String> {
    if !matches!(prefs.camera_rotation_deg, 0 | 90 | 180 | 270) {
        return Err("invalid_rotation".to_string());
    }
    if !(1024..=65535).contains(&prefs.web_port) {
        return Err("invalid_web_port".to_string());
    }
    let url = &prefs.rtsp_publish_url;
    if !url.is_empty() && !url.starts_with("rtsp://") && !url.starts_with("rtsps://") {
        return Err("invalid_rtsp_url".to_string());
    }
    Ok(())
}

/// Write `contents` to a sibling temp file then rename for atomicity.
/// 先写同目录临时文件再 rename，保证原子性。
fn write_atomic(path: &Path, contents: &str) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent).map_err(|_| "write_failed".to_string())?;
        }
    }
    let tmp = path.with_extension("tmp");
    {
        use std::io::Write;
        let mut file = std::fs::File::create(&tmp).map_err(|_| "write_failed".to_string())?;
        file.write_all(contents.as_bytes())
            .map_err(|_| "write_failed".to_string())?;
        file.sync_all().map_err(|_| "write_failed".to_string())?;
    }
    std::fs::rename(&tmp, path).map_err(|_| "write_failed".to_string())?;
    Ok(())
}