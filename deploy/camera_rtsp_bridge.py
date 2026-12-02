#!/usr/bin/env python3
"""Bridge the unified camera pipeline into the MediaMTX camera path.

The node subscribes to /image_raw/compressed and feeds an encoder process that
encodes H.264 and pushes RTSP to the loopback MediaMTX camera path, so the
browser pulls video through MediaMTX WHEP while the capture device stays
owned by the single unified pipeline.

把统一相机管道接入 MediaMTX camera 路径。节点订阅 /image_raw/compressed，
喂给编码子进程转为 H.264 并向本机 MediaMTX camera 路径推送 RTSP；
浏览器经 MediaMTX WHEP 拉流，采集设备仍归唯一统一管道所有。
"""

import os
import signal
import subprocess
import time

import rclpy
from rclpy.node import Node
from rclpy.qos import HistoryPolicy, QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import CompressedImage

TOPIC = '/image_raw/compressed'

# Loopback push target; MediaMTX binds RTSP to 127.0.0.1:8554 (render.py), and
# the anonymous loopback publish right is granted to its any user there.
# 环回推流目标；MediaMTX 的 RTSP 绑定 127.0.0.1:8554（见 render.py），
# 匿名环回推流权授予其 any 用户。
RTSP_URL = 'rtsp://127.0.0.1:8554/camera'

# Throttle: the bridge feeds 10 fps regardless of the camera publish rate.
# 限速：无论相机发布频率如何，桥固定按 10 fps 喂帧。
FRAME_INTERVAL = 0.1

ENCODER_COMMANDS = {
    'software': [
        'ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error',
        '-framerate', '10', '-f', 'mjpeg', '-fflags', 'nobuffer', '-i', 'pipe:0',
        '-c:v', 'libx264', '-preset', 'veryfast', '-tune', 'zerolatency',
        '-pix_fmt', 'yuv420p', '-g', '10', '-r', '10',
        '-an', '-f', 'rtsp', '-rtsp_transport', 'tcp', RTSP_URL,
    ],
    'rockchip': [
        'gst-launch-1.0', '-q', 'fdsrc', 'fd=0', 'do-timestamp=true',
        # Set the JPEG feed rate before the parser negotiates its output caps.
        # 在 JPEG 解析器协商输出格式前声明输入帧率。
        '!', 'image/jpeg,framerate=10/1', '!', 'jpegparse', '!', 'mppjpegdec',
        '!', 'mpph264enc', 'profile=baseline', 'gop=10', 'bps=1600000',
        '!', 'h264parse', '!', 'rtspclientsink', 'protocols=tcp', f'location={RTSP_URL}',
    ],
}

# The unified camera node publishes with BEST_EFFORT reliability, so a default
# (RELIABLE) subscription never matches and receives no frames; video tolerates
# loss, hence BEST_EFFORT with depth 1 keeps only the freshest frame.
# 统一相机节点以 BEST_EFFORT 可靠性发布，默认（RELIABLE）订阅无法匹配、收不到帧；
# 视频容忍丢帧，故用 BEST_EFFORT 且深度 1，只保留最新一帧。
SUB_QOS = QoSProfile(
    depth=1,
    history=HistoryPolicy.KEEP_LAST,
    reliability=ReliabilityPolicy.BEST_EFFORT,
)


class CameraRtspBridge(Node):
    """Feed throttled JPEG frames to an RTSP publisher child.
    把限速后的 JPEG 帧喂给 RTSP 发布子进程。
    """

    def __init__(self):
        super().__init__('camera_rtsp_bridge')
        encoder = os.environ.get('IIR_CAMERA_ENCODER', 'software')
        if encoder not in ENCODER_COMMANDS:
            raise ValueError(f'Unsupported IIR_CAMERA_ENCODER: {encoder}')
        self.encoder_command = ENCODER_COMMANDS[encoder]
        self.proc = None
        self.last = 0.0
        self.stopping = False
        self.sub = self.create_subscription(CompressedImage, TOPIC, self.on_frame, SUB_QOS)
        # systemd stops with SIGTERM; raising out of a signal handler can leave
        # rclpy's spin blocked in native code, which makes stop/restart hang.
        # Set a flag instead and let the bounded spin loop below observe it.
        # systemd 以 SIGTERM 停止；从信号处理器里抛异常可能让 rclpy 的 spin 卡在
        # 原生代码中，导致停止/重启挂住。改为置标志位，由下方带超时的 spin 循环观察。
        signal.signal(signal.SIGTERM, self._on_term)

    def _on_term(self, *_):
        self.stopping = True

    def _spawn(self):
        self.proc = subprocess.Popen(
            self.encoder_command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)

    def on_frame(self, msg):
        now = time.monotonic()
        if now - self.last < FRAME_INTERVAL:
            return
        self.last = now
        if self.proc is None or self.proc.poll() is not None:
            self._spawn()
        try:
            self.proc.stdin.write(msg.data)
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError, OSError):
            # The encoder exited; respawn on the next frame.
            # 编码子进程已退出；下一帧时重新拉起。
            self.proc = None

    def run(self):
        # Bounded spin so the SIGTERM flag is polled within 200 ms.
        # 带超时的 spin，使 SIGTERM 标志位在 200 ms 内被轮询到。
        while rclpy.ok() and not self.stopping:
            rclpy.spin_once(self, timeout_sec=0.2)


def main():
    rclpy.init()
    bridge = CameraRtspBridge()
    try:
        bridge.run()
    finally:
        if bridge.proc is not None and bridge.proc.poll() is None:
            bridge.proc.stdin.close()
            bridge.proc.terminate()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
