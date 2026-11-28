from pathlib import Path
import hashlib
import json
import time
import cv2
import numpy as np
import onnxruntime as ort

out_dir = Path('/tmp/iir-depth-static')
image_path = Path('/home/snow/.codex/worktrees/wp4-live-acceptance/inspection-robot/docs/evidence/wp4-20261128/ground-calibration/current-frame-20261128.jpg')
image = cv2.imread(str(image_path), cv2.IMREAD_COLOR)
if image is None:
    raise RuntimeError('Unable to decode input image')
options = ort.SessionOptions()
options.intra_op_num_threads = 2
options.inter_op_num_threads = 1
results = []
for path in sorted(out_dir.glob('*.onnx')):
    session = ort.InferenceSession(str(path), options, providers=['CPUExecutionProvider'])
    inp = session.get_inputs()[0]
    height, width = inp.shape[-2:]
    resized = cv2.resize(image, (width, height), interpolation=cv2.INTER_LINEAR)
    rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
    tensor = np.ascontiguousarray(rgb.transpose(2, 0, 1)[None], dtype=np.float32) / 255.0
    started = time.perf_counter()
    result = session.run(None, {inp.name: tensor})[0]
    duration_ms = (time.perf_counter() - started) * 1000
    if not np.isfinite(result).all():
        raise ValueError(f'{path.name}: non-finite output')
    depth = np.squeeze(result)
    if depth.shape != (height, width):
        raise ValueError(f'{path.name}: unexpected output shape {depth.shape}')
    low, high = float(depth.min()), float(depth.max())
    if high <= low:
        raise ValueError(f'{path.name}: constant output')
    preview = ((depth - low) / (high - low) * 255).astype(np.uint8)
    preview = cv2.applyColorMap(preview, cv2.COLORMAP_TURBO)
    preview = cv2.resize(preview, (image.shape[1], image.shape[0]), interpolation=cv2.INTER_NEAREST)
    np.save(out_dir / (path.stem + '.npy'), depth)
    if not cv2.imwrite(str(out_dir / (path.stem + '.png')), preview):
        raise RuntimeError(f'{path.name}: cannot save preview')
    results.append({'model': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                    'input_shape': list(tensor.shape), 'output_shape': list(result.shape),
                    'finite': True, 'min': low, 'max': high, 'mean': float(depth.mean()),
                    'first_cpu_inference_ms': duration_ms})
summary = {'status': 'offline_static_exploration_only', 'image': str(image_path),
           'image_sha256': hashlib.sha256(image_path.read_bytes()).hexdigest(),
           'results': results}
(out_dir / 'onnx-static-summary.json').write_text(json.dumps(summary, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, indent=2))
