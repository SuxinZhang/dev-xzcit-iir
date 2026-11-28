from pathlib import Path
import hashlib
import json
import cv2
import numpy as np
from rknn.api import RKNN

root = Path('/tmp/iir-depth-static')
source = root / 'fast_depth_128x160.onnx'
target = root / 'fast_depth_128x160_rk3588_fp16.rknn'
reference = np.load(root / 'fast_depth_128x160.npy')
image = cv2.imread('/home/snow/.codex/worktrees/wp4-live-acceptance/inspection-robot/docs/evidence/wp4-20261128/ground-calibration/current-frame-20261128.jpg')
if image is None:
    raise RuntimeError('Input image could not be read')
image = cv2.cvtColor(cv2.resize(image, (160, 128)), cv2.COLOR_BGR2RGB)
rknn = RKNN(verbose=False)
try:
    steps = [
        ('config', lambda: rknn.config(mean_values=[[0, 0, 0]], std_values=[[255, 255, 255]], target_platform='rk3588')),
        ('load_onnx', lambda: rknn.load_onnx(model=str(source))),
        ('build', lambda: rknn.build(do_quantization=False)),
        ('export_rknn', lambda: rknn.export_rknn(str(target))),
        ('init_runtime', lambda: rknn.init_runtime()),
    ]
    for name, step in steps:
        status = step()
        if status != 0:
            raise RuntimeError(f'{name} failed: {status}')
    outputs = rknn.inference(inputs=[image[None]], data_format=['nhwc'])
    if outputs is None or len(outputs) != 1:
        raise ValueError('Unexpected simulator output count')
    result = np.squeeze(outputs[0])
    if result.shape != reference.shape or not np.isfinite(result).all():
        raise ValueError(f'Unexpected or non-finite output: {result.shape}')
    delta = np.abs(result.astype(np.float64) - reference.astype(np.float64))
    summary = {'status': 'simulator_only_not_for_deployment', 'source': source.name,
               'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
               'model': target.name, 'model_sha256': hashlib.sha256(target.read_bytes()).hexdigest(),
               'shape': list(result.shape), 'finite': True, 'min': float(result.min()),
               'max': float(result.max()), 'mean_abs_error': float(delta.mean()),
               'max_abs_error': float(delta.max())}
    np.save(root / 'fast_depth_128x160_simulator.npy', result)
    (root / 'rknn-simulator-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(summary, indent=2))
finally:
    rknn.release()
