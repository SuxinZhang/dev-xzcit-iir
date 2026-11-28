#!/usr/bin/env bash
# Start the navigation perception, EKF, navigation vision, and Nav2 localization/navigation stack.
# Loaded via /opt/iir/current by default and configurable via environment variables.
# 启动 opi_robot（雷达/相机/融合）、EKF、iir_navigation_vision 与 Nav2 定位/导航栈；
# 默认从 /opt/iir/current 加载，并支持环境变量覆盖。
set -euo pipefail

IIR_DEPLOY_DIR="${IIR_DEPLOY_DIR:-/opt/iir/current/deploy}"
root=$(cd "$IIR_DEPLOY_DIR/.." && pwd)
IIR_ROS_SETUP="${IIR_ROS_SETUP:-/opt/ros/humble/setup.bash}"
IIR_ROS_WS_SETUP="${IIR_ROS_WS_SETUP:-$root/Master/ROS/ros2_ws/install/setup.bash}"

video_device="${IIR_CAMERA_DEVICE:-/dev/v4l/by-id/usb-HD_720P_Webcam_HD_720P_Webcam_20130901-video-index0}"
if [ -n "${IIR_LIDAR_PORT:-}" ]; then
    lidar_port="$IIR_LIDAR_PORT"
elif [ -e /dev/iir_lidar ]; then
    lidar_port="/dev/iir_lidar"
else
    lidar_port="/dev/ttyUSB0"
fi
enable_cmd_vel="${IIR_NAV_ENABLE_CMD_VEL:-true}"
body_half_length="${IIR_BODY_HALF_LENGTH:-0.2}"
body_half_width="${IIR_BODY_HALF_WIDTH:-0.2}"
body_center_x="${IIR_BODY_CENTER_X:--0.08}"

nav_vision_enable="${IIR_NAV_VISION_ENABLE:-false}"
nav_vision_model="${IIR_NAV_VISION_MODEL:-}"
camera_calib="${IIR_CAMERA_CALIB:-}"
ground_calib="${IIR_GROUND_CALIB:-}"

ekf_params="${IIR_EKF_PARAMS:-$root/Master/ROS/config/ekf.yaml}"
loc_launch="${IIR_LOC_LAUNCH:-$root/Master/ROS/nav2/nav2_localization.launch.py}"
loc_params="${IIR_LOC_PARAMS:-$root/Master/ROS/config/localization_params.yaml}"
nav_launch="${IIR_NAV_LAUNCH:-$root/Master/ROS/nav2/nav2_navigation.launch.py}"
nav2_params="${IIR_NAV2_PARAMS:-$root/Master/ROS/nav2/nav2_params_20261120.yaml}"
relay_script="${IIR_NAV_RELAY_SCRIPT:-$root/Master/ROS/nav2/nav_relay.py}"
nav_max_speed="${IIR_NAV_MAX_SPEED:-0.12}"
nav_min_turning_radius="${IIR_NAV_MIN_TURNING_RADIUS:-0.0}"

set +u
source "$IIR_ROS_SETUP"
source "$IIR_ROS_WS_SETUP"
set -u

cd "$root"

pids=()
cleanup() {
    local sig="${1:-INT}"
    for pid in "${pids[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
            # Terminate descendants of ros2 launch wrappers before stopping the wrapper itself.
            # 在停止 ros2 launch 包装进程前清理其子进程树，防止残留 amcl/ekf/lidar 进程冲突。
            pkill "-$sig" -P "$pid" 2>/dev/null || true
            kill "-$sig" "$pid" 2>/dev/null || true
        fi
    done
    # Give Nav2/launch nodes up to 2 s for graceful shutdown, then force-kill stragglers
    # so host OTA restarts stay well within the 30 s rollback budget.
    # 最多等待 2 秒让 Nav2/launch 优雅退出，超时即强杀残留子进程以满足 30 秒 OTA 回滚时限。
    local i alive
    for i in $(seq 1 20); do
        alive=0
        for pid in "${pids[@]}"; do
            if kill -0 "$pid" 2>/dev/null; then
                alive=1
                break
            fi
        done
        [ "$alive" -eq 0 ] && break
        sleep 0.1
    done
    for pid in "${pids[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
            pkill -KILL -P "$pid" 2>/dev/null || true
            kill -KILL "$pid" 2>/dev/null || true
        fi
    done
    wait 2>/dev/null || true
}
trap 'cleanup INT; exit 0' INT TERM

# 1. opi_robot (camera, lidar, fusion, web_debug) and optional iir_navigation_vision.
# Only pass optional path args when non-empty because ROS 2 Humble rejects 'arg:='.
# 1. 启动 opi_robot（相机、雷达、融合、调试节点）及可选的 iir_navigation_vision 导航视觉节点。
# 仅在可选路径非空时传参，避免 ROS 2 Humble 拒绝空值 'arg:='。
robot_launch_args=(
    "video_device:=$video_device"
    "lidar_port:=$lidar_port"
    "enable_cmd_vel:=$enable_cmd_vel"
    "body_half_length:=$body_half_length"
    "body_half_width:=$body_half_width"
    "body_center_x:=$body_center_x"
    "enable_navigation_vision:=$nav_vision_enable"
    "enable_web_debug:=false"
)
[ -n "$nav_vision_model" ] && robot_launch_args+=("vision_model_file:=$nav_vision_model")
[ -n "$camera_calib" ] && robot_launch_args+=("camera_calibration_file:=$camera_calib")
[ -n "$ground_calib" ] && robot_launch_args+=("ground_calibration_file:=$ground_calib")
ros2 launch opi_robot robot.launch.py "${robot_launch_args[@]}" &
pids+=("$!")

# 2. Static TFs measured for C50C-V4.3 (laser, ultrasonic_front, imu_link, camera_link).
# 2. 发布 C50C-V4.3 实测静态外参变换（雷达、前置超声波、IMU、前视相机）。
ros2 run tf2_ros static_transform_publisher \
    --x 0.105 --y 0 --z 0.25 --qx 0 --qy 0 --qz 0 --qw 1 \
    --frame-id base_link --child-frame-id laser &
pids+=("$!")

ros2 run tf2_ros static_transform_publisher \
    --x 0.20 --y 0 --z 0.055 --qx 0 --qy 0 --qz 0 --qw 1 \
    --frame-id base_link --child-frame-id ultrasonic_front &
pids+=("$!")

ros2 run tf2_ros static_transform_publisher \
    --x 0 --y 0 --z 0.05 --qx 0 --qy 0 --qz 0 --qw 1 \
    --frame-id base_link --child-frame-id imu_link &
pids+=("$!")

# Candidate camera pose fitted from ground points with the measured position fixed.
# 相机位姿为固定实测位置后根据地面点拟合的候选值。
ros2 run tf2_ros static_transform_publisher \
    --x -0.165 --y 0 --z 0.70 --roll 0.0776910224 --pitch 0.6029775832 --yaw 0.0906940116 \
    --frame-id base_link --child-frame-id camera_link &
pids+=("$!")

# 3. EKF odometry fusion node (/odom_candidate + /imu/data_raw -> odom->base_link TF).
# 3. 启动 EKF 里程计融合节点（融合编码器候选里程计与 IMU 角速度）。
ros2 run robot_localization ekf_node --ros-args \
    -r __node:=ekf_filter_node \
    --params-file "$ekf_params" &
pids+=("$!")

# 4. Nav2 localization (map_server + AMCL) and navigation stack (controller/planner/relay).
# 4. 启动 Nav2 定位栈（map_server + AMCL）与导航控制栈（规划/控制/滞回中继）。
ros2 launch "$loc_launch" \
    params_file:="$loc_params" \
    use_sim_time:=false \
    autostart:=true &
pids+=("$!")

ros2 launch "$nav_launch" \
    params_file:="$nav2_params" \
    relay_script:="$relay_script" \
    use_sim_time:=false \
    autostart:=true \
    start_relay:=true \
    max_speed:="$nav_max_speed" \
    min_turning_radius:="$nav_min_turning_radius" &
pids+=("$!")

# Exit non-zero if any supervised navigation process exits unexpectedly so systemd restarts the unit.
# 监控子进程存活状态，任意核心子进程异常退出即清理并非零退出以便 systemd 重启恢复。
wait -n "${pids[@]}"
rc=$?
cleanup INT
exit "$rc"
