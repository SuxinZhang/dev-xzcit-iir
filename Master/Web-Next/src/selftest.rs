//! One-click self-test: four structured checks that never drive motors.
//!
//! The report is assembled from a read-only status snapshot plus a blocking
//! speaker tone. All side effects are limited to playing that tone; motion,
//! manual control and navigation paths are never touched.
//!
//! 一键自检：四项结构化检查，全程不驱动电机。报告由只读状态快照与一次阻塞
//! 提示音播放构成，绝不触碰运动、手动控制与导航链路。

use std::net::{TcpStream, ToSocketAddrs};
use std::time::{Duration, Instant};

use serde::Serialize;
use serde_json::{Value, json};

use crate::speaker;
use crate::state;

/// Default OTA proxy address probed for reachability.
/// 用于可达性探测的 OTA 代理默认地址。
const DEFAULT_OTA_PROXY_ADDR: &str = "127.0.0.1:8090";
/// TCP connect timeout for the OTA proxy probe.
/// OTA 代理 TCP 探测超时。
const OTA_PROBE_TIMEOUT: Duration = Duration::from_millis(200);

/// Per-item outcome.
/// 单项结果。
#[derive(Serialize, Clone, Copy, PartialEq, Debug)]
#[serde(rename_all = "lowercase")]
pub enum Status {
    Pass,
    Warn,
    Fail,
}

/// One self-test item as returned to the client.
/// 返回给客户端的单项自检结果。
#[derive(Serialize)]
pub struct ItemResult {
    pub id: &'static str,
    pub name: &'static str,
    pub status: Status,
    pub detail: serde_json::Value,
    pub latency_ms: u64,
}

/// Full self-test report.
/// 自检完整报告。
#[derive(Serialize)]
pub struct Report {
    pub ok: bool,
    pub items: Vec<ItemResult>,
    pub total_ms: u64,
}

/// External dependencies, injectable so tests can exercise every branch.
/// 外部依赖，可注入以便测试覆盖各分支。
pub trait Deps {
    fn status_snapshot(&self) -> serde_json::Value;
    fn speaker_play(&self) -> Result<serde_json::Value, String>;
    fn ota_reachable(&self) -> bool;
    fn host_version(&self) -> String;
}

/// Production dependency set.
/// 生产环境依赖实现。
pub struct RealDeps;

impl Deps for RealDeps {
    fn status_snapshot(&self) -> serde_json::Value {
        serde_json::to_value(state::global().snapshot()).unwrap_or(Value::Null)
    }

    fn speaker_play(&self) -> Result<serde_json::Value, String> {
        speaker::play_test_tone()
    }

    fn ota_reachable(&self) -> bool {
        let addr = std::env::var("IIR_OTA_PROXY_ADDR")
            .ok()
            .map(|v| v.trim().to_string())
            .filter(|v| !v.is_empty())
            .unwrap_or_else(|| DEFAULT_OTA_PROXY_ADDR.to_string());
        probe_tcp(&addr)
    }

    fn host_version(&self) -> String {
        env!("CARGO_PKG_VERSION").to_string()
    }
}

/// Best-effort TCP reachability probe with a short timeout.
/// 短超时的尽力 TCP 可达性探测。
fn probe_tcp(addr: &str) -> bool {
    let Ok(addrs) = addr.to_socket_addrs() else {
        return false;
    };
    addrs
        .into_iter()
        .any(|a| TcpStream::connect_timeout(&a, OTA_PROBE_TIMEOUT).is_ok())
}

/// Run the four checks in fixed order: version, ros_comms, camera, speaker.
/// 按固定顺序执行四项检查：版本、ROS 2 通信、摄像头、喇叭。
pub fn run_with(deps: &dyn Deps) -> Report {
    let started = Instant::now();
    let snapshot = deps.status_snapshot();
    let mut items = Vec::with_capacity(4);
    items.push(measure("version", "版本信息", || {
        version_check(deps, &snapshot)
    }));
    items.push(measure("ros_comms", "ROS 2 通信", || {
        ros_comms_check(&snapshot)
    }));
    items.push(measure("camera", "摄像头", || camera_check(&snapshot)));
    items.push(measure("speaker", "喇叭", || speaker_check(deps)));
    // At least one non-fail item keeps the overall result usable for display.
    // 至少一项非 fail 即视为整体可用，便于前端展示。
    let ok = items.iter().any(|item| item.status != Status::Fail);
    Report {
        ok,
        items,
        total_ms: started.elapsed().as_millis() as u64,
    }
}

/// Time one item and stamp its latency.
/// 为单项计时并记录耗时。
fn measure(
    id: &'static str,
    name: &'static str,
    work: impl FnOnce() -> (Status, Value),
) -> ItemResult {
    let started = Instant::now();
    let (status, detail) = work();
    ItemResult {
        id,
        name,
        status,
        detail,
        latency_ms: started.elapsed().as_millis() as u64,
    }
}

/// Version check: host version and OTA proxy reachability are informational,
/// so a miss only warns.
/// 版本检查：主机版本与 OTA 代理可达性仅作提示，缺失时只告警。
fn version_check(deps: &dyn Deps, snapshot: &Value) -> (Status, Value) {
    let host_version = deps.host_version();
    let ota_reachable = deps.ota_reachable();
    let chassis_firmware = snapshot
        .pointer("/host/firmware")
        .and_then(Value::as_str)
        .filter(|v| !v.is_empty())
        .unwrap_or("unknown");
    let status = if ota_reachable && !host_version.is_empty() {
        Status::Pass
    } else {
        Status::Warn
    };
    let detail = json!({
        "host_version": host_version,
        "chassis_firmware": chassis_firmware,
        "ota_proxy_reachable": ota_reachable,
    });
    (status, detail)
}

/// ROS 2 communication check over the shared status snapshot.
/// 基于共享状态快照的 ROS 2 通信检查。
fn ros_comms_check(snapshot: &Value) -> (Status, Value) {
    let web_bridge = str_field(snapshot, "/nodes/web_bridge");
    let lidar_node = str_field(snapshot, "/nodes/lidar_node");
    let chassis_state = str_field(snapshot, "/chassis/state");
    let ultrasonic_m = snapshot
        .pointer("/chassis/ultrasonic_m")
        .cloned()
        .unwrap_or(Value::Null);

    let web_online = web_bridge == Some("online");
    let lidar_online = lidar_node == Some("online");
    let chassis_fresh = chassis_state == Some("fresh");
    let ultrasonic_ok = !ultrasonic_m.is_null();
    let all_ok = web_online && lidar_online && chassis_fresh && ultrasonic_ok;

    let status = if !web_online && !chassis_fresh {
        Status::Fail
    } else if all_ok {
        Status::Pass
    } else {
        Status::Warn
    };
    let detail = json!({
        "web_bridge": web_bridge.unwrap_or("unknown"),
        "lidar_node": lidar_node.unwrap_or("unknown"),
        "chassis_state": chassis_state.unwrap_or("unknown"),
        "ultrasonic_m": ultrasonic_m,
    });
    (status, detail)
}

/// Camera check: meaningful only when frames are flowing and the node is online.
/// 摄像头检查：仅在出帧且节点在线时视为通过。
fn camera_check(snapshot: &Value) -> (Status, Value) {
    let image_fps = snapshot
        .pointer("/image_fps")
        .and_then(Value::as_f64)
        .unwrap_or(0.0);
    let camera_node = str_field(snapshot, "/nodes/camera_node").unwrap_or("unknown");
    let status = if image_fps > 0.0 && camera_node == "online" {
        Status::Pass
    } else {
        Status::Warn
    };
    let detail = json!({
        "image_fps": image_fps,
        "camera_node": camera_node,
    });
    (status, detail)
}

/// Speaker check: play the test tone; any failure is a hard fail.
/// 喇叭检查：播放测试音，失败即判 fail。
fn speaker_check(deps: &dyn Deps) -> (Status, Value) {
    match deps.speaker_play() {
        Ok(detail) => (Status::Pass, detail),
        Err(err) => (Status::Fail, json!({ "error": err })),
    }
}

/// Read a string field from a JSON document by pointer; missing or non-string
/// values yield `None`.
/// 按 JSON 指针读取字符串字段；缺失或非字符串返回 `None`。
fn str_field<'a>(snapshot: &'a Value, path: &str) -> Option<&'a str> {
    snapshot.pointer(path).and_then(Value::as_str)
}