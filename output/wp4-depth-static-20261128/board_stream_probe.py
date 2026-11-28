from pathlib import Path
import hashlib
import json
import time
import cv2
import numpy as np
import psutil
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rknnlite.api import RKNNLite
from sensor_msgs.msg import CompressedImage

root = Path('/tmp/iir-depth-static-20261128')
model_path = root / 'fast_depth_128x160_rk3588_fp16.rknn'
records = []
metrics = []
process = psutil.Process()
psutil.cpu_percent()
process.cpu_percent()
last_metrics = 0.0

def sample_metrics():
    values = {'elapsed_s': time.monotonic() - started,
              'system_cpu_percent': psutil.cpu_percent(),
              'process_cpu_percent_one_core': process.cpu_percent()}
    for path in sorted(Path('/sys/class/thermal').glob('thermal_zone*')):
        label = (path / 'type').read_text().strip()
        if label in ('soc-thermal', 'npu-thermal'):
            values[label] = float((path / 'temp').read_text().strip()) / 1000.0
    metrics.append(values)

class Probe(Node):
    def __init__(self, runtime):
        super().__init__('iir_depth_static_probe')
        self.runtime = runtime
        self.previous_stamp = 0
        self.subscription = self.create_subscription(
            CompressedImage, '/image_raw/compressed', self.on_image,
            qos_profile_sensor_data)

    def on_image(self, msg):
        global last_metrics
        callback_start = time.perf_counter()
        stamp = msg.header.stamp.sec * 1_000_000_000 + msg.header.stamp.nanosec
        age_s = (time.time_ns() - stamp) / 1_000_000_000.0
        if stamp <= self.previous_stamp or age_s < 0 or age_s > 0.5:
            raise ValueError(f'Invalid, duplicate, or stale camera stamp: {stamp}, age={age_s}')
        self.previous_stamp = stamp
        image = cv2.imdecode(np.frombuffer(msg.data, np.uint8), cv2.IMREAD_COLOR)
        if image is None or image.shape != (720, 1280, 3):
            raise ValueError(f'Invalid image dimensions: {None if image is None else image.shape}')
        image = cv2.cvtColor(cv2.resize(image, (160, 128)), cv2.COLOR_BGR2RGB)
        infer_start = time.perf_counter()
        result = self.runtime.inference(inputs=[image[None]], data_format=['nhwc'])
        infer_ms = (time.perf_counter() - infer_start) * 1000
        if result is None or len(result) != 1:
            raise ValueError('Unexpected RKNN output count')
        output = np.squeeze(result[0])
        if output.shape != (128, 160) or not np.isfinite(output).all():
            raise ValueError(f'Non-finite or unexpected RKNN output: {output.shape}')
        records.append({'camera_stamp_ns': stamp, 'image_age_s': age_s,
                        'inference_ms': infer_ms,
                        'total_callback_ms': (time.perf_counter() - callback_start) * 1000,
                        'output_min': float(output.min()), 'output_max': float(output.max())})
        if time.monotonic() - last_metrics >= 1:
            sample_metrics()
            last_metrics = time.monotonic()

runtime = RKNNLite()
node = None
started = time.monotonic()
try:
    status = runtime.load_rknn(str(model_path))
    if status != 0:
        raise RuntimeError(f'load_rknn failed: {status}')
    status = runtime.init_runtime()
    if status != 0:
        raise RuntimeError(f'init_runtime failed: {status}')
    rclpy.init()
    node = Probe(runtime)
    sample_metrics()
    deadline = time.monotonic() + 90
    while len(records) < 100:
        if time.monotonic() >= deadline:
            raise TimeoutError(f'Only {len(records)} valid frames received in 90 seconds')
        rclpy.spin_once(node, timeout_sec=1.0)
    sample_metrics()
    inference = np.array([item['inference_ms'] for item in records])
    callback = np.array([item['total_callback_ms'] for item in records])
    elapsed_stamps = (records[-1]['camera_stamp_ns'] - records[0]['camera_stamp_ns']) / 1e9
    summary = {'status': 'static_stream_probe_only_not_obstacle_acceptance',
               'model_sha256': hashlib.sha256(model_path.read_bytes()).hexdigest(),
               'frame_count': len(records), 'nonfinite_output_frames': 0,
               'inference_ms_mean': float(inference.mean()),
               'inference_ms_p95': float(np.percentile(inference, 95)),
               'inference_equivalent_fps': float(1000 / inference.mean()),
               'callback_ms_mean': float(callback.mean()),
               'callback_ms_p95': float(np.percentile(callback, 95)),
               'received_camera_fps': float((len(records) - 1) / elapsed_stamps),
               'max_frame_age_s': max(item['image_age_s'] for item in records),
               'metrics': metrics, 'frames': records}
    (root / 'board-stream-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in summary.items() if key != 'frames'}, indent=2))
finally:
    if node is not None:
        node.destroy_node()
        rclpy.shutdown()
    runtime.release()
