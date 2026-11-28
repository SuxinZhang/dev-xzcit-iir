from pathlib import Path
import hashlib
import json
import time
import cv2
import numpy as np
from rknnlite.api import RKNNLite

root = Path('/tmp/iir-depth-static-20261128')
model = root / 'fast_depth_128x160_rk3588_fp16.rknn'
image_file = root / 'current-frame-20261128.jpg'
image = cv2.imread(str(image_file), cv2.IMREAD_COLOR)
if image is None:
    raise RuntimeError('Input image could not be decoded')
image = cv2.cvtColor(cv2.resize(image, (160, 128)), cv2.COLOR_BGR2RGB)
runtime = RKNNLite()
try:
    status = runtime.load_rknn(str(model))
    if status != 0:
        raise RuntimeError(f'load_rknn failed: {status}')
    status = runtime.init_runtime()
    if status != 0:
        raise RuntimeError(f'init_runtime failed: {status}')
    start = time.perf_counter()
    outputs = runtime.inference(inputs=[image[None]], data_format=['nhwc'])
    duration_ms = (time.perf_counter() - start) * 1000
    if outputs is None or len(outputs) != 1:
        raise ValueError('Unexpected output count')
    output = np.squeeze(outputs[0])
    if output.shape != (128, 160) or not np.isfinite(output).all():
        raise ValueError(f'Unexpected or non-finite output: {output.shape}')
    np.save(root / 'board-single-output.npy', output)
    summary = {'status': 'single_static_frame_not_acceptance',
               'model_sha256': hashlib.sha256(model.read_bytes()).hexdigest(),
               'image_sha256': hashlib.sha256(image_file.read_bytes()).hexdigest(),
               'shape': list(output.shape), 'finite': True,
               'min': float(output.min()), 'max': float(output.max()),
               'inference_call_ms': duration_ms}
    (root / 'board-single-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
finally:
    runtime.release()
