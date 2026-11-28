# 五件套骨架

按此结构拆分。以下代码以"标准三输入 + `(N, 6)` 框 + `(N,)` 数量"为目标契约，**确认过探针输出后再套用**。

## config.py

以下全部为**显式常量**，取值来自第 0 步收集的答案。不要写成 `os.getenv(...)` 兜底形式——用户会误以为环境变量能覆盖它。

```python
class Config:
    MODEL_DIR = "./models"                       # ← 第 0 步答案
    CONF_THRESHOLD = 0.5                         # ← 第 0 步答案
    INPUT_SIZE = (608, 608)                      # ← 第 0 步答案（infer_cfg.yml 的 image_shape）
    MEAN = [0.485, 0.456, 0.406]                 # ← 第 0 步答案
    STD = [0.229, 0.224, 0.225]                  # ← 第 0 步答案
    INPUT_NAMES = ["im_shape", "image", "scale_factor"]
    CLASSES = ["person", "hat"]                  # ← 第 0 步答案，顺序须与 label_list.txt 一致
    COLORS = [(0, 255, 0), (0, 0, 255)]          # 与 CLASSES 等长，BGR
```

`COLORS` 是唯一允许自行生成的字段：按 `CLASSES` 长度循环取固定色板即可，不属于需要收集的参数。

## preprocess.py

```python
import cv2
import numpy as np
from config import Config


def _to_input(img):
    """BGR uint8 -> 归一化后的 [1, 3, H, W] float32。"""
    resized = cv2.resize(img, Config.INPUT_SIZE)
    data = resized.astype(np.float32) / 255.0
    for i in range(3):
        data[:, :, i] = (data[:, :, i] - Config.MEAN[i]) / Config.STD[i]
    return np.expand_dims(data.transpose(2, 0, 1), axis=0)


def preprocess_frame(frame):
    """直接吃内存帧，摄像头模式用这个，避免每帧落盘。"""
    h, w = frame.shape[:2]
    im_shape = np.array([[Config.INPUT_SIZE[0], Config.INPUT_SIZE[1]]], dtype=np.float32)
    scale_factor = np.array(
        [[Config.INPUT_SIZE[0] / h, Config.INPUT_SIZE[1] / w]], dtype=np.float32
    )
    return frame, _to_input(frame), im_shape, scale_factor


def preprocess(image_path):
    img = cv2.imread(image_path)
    if img is None:
        raise ValueError(f"无法读取图片: {image_path}")
    return preprocess_frame(img)
```

## postprocess.py

```python
from config import Config


def postprocess(boxes, num_detections, origin_shape):
    results = []
    num = int(num_detections[0]) if hasattr(num_detections, "__len__") else int(num_detections)
    if num == 0:
        return results

    h, w = origin_shape
    for i in range(num):
        box = boxes[i]                    # 按行取，不要写成 boxes[0][i * 6]
        cls_id = int(box[0])
        score = float(box[1])
        if score < Config.CONF_THRESHOLD:
            continue
        # 坐标已是原图坐标时，直接裁剪；若探针显示是输入尺寸坐标，此处再乘 scale_factor
        x1 = max(0, int(box[2]))
        y1 = max(0, int(box[3]))
        x2 = min(w - 1, int(box[4]))
        y2 = min(h - 1, int(box[5]))
        results.append({
            "class_id": cls_id,
            "class_name": Config.CLASSES[cls_id],
            "score": score,
            "bbox": [x1, y1, x2, y2],
        })
    return results
```

## visualize.py

```python
import cv2
from config import Config


def visualize(image, results, output_path=None):
    for r in results:
        x1, y1, x2, y2 = r["bbox"]
        color = Config.COLORS[r["class_id"]]
        cv2.rectangle(image, (x1, y1), (x2, y2), color, 2)
        label = f"{r['class_name']}: {r['score']:.2f}"
        (tw, th), base = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
        cv2.rectangle(image, (x1, y1 - th - base), (x1 + tw, y1), color, -1)
        cv2.putText(image, label, (x1, y1 - base), cv2.FONT_HERSHEY_SIMPLEX,
                    0.5, (255, 255, 255), 2)
    if output_path:
        cv2.imwrite(output_path, image)
    return image
```

## infer.py

```python
import argparse
import os
import time

import cv2
from paddle.inference import Config as PaddleConfig
from paddle.inference import create_predictor

from config import Config
from postprocess import postprocess
from preprocess import preprocess, preprocess_frame
from visualize import visualize


def load_model():
    model_file = os.path.join(Config.MODEL_DIR, "model.pdmodel")
    params_file = os.path.join(Config.MODEL_DIR, "model.pdiparams")
    if not (os.path.exists(model_file) and os.path.exists(params_file)):
        raise FileNotFoundError(f"模型文件不存在: {Config.MODEL_DIR}")
    cfg = PaddleConfig(model_file, params_file)
    cfg.enable_use_gpu(100, 0)          # 无 GPU 时改 disable_gpu()
    cfg.disable_glog_info()
    cfg.switch_ir_optim(True)
    cfg.enable_memory_optim()
    return create_predictor(cfg)


def _feed(predictor, img_data, im_shape, scale_factor):
    values = {"image": img_data, "im_shape": im_shape, "scale_factor": scale_factor}
    for name in predictor.get_input_names():     # 按名字匹配，不按顺序
        if name in values:
            predictor.get_input_handle(name).copy_from_cpu(values[name])


def _run(predictor):
    predictor.run()
    names = predictor.get_output_names()
    boxes = predictor.get_output_handle(names[0]).copy_to_cpu()
    num = predictor.get_output_handle(names[1]).copy_to_cpu()
    return boxes, num


def infer_single(predictor, image_path, output_dir=None):
    img, img_data, im_shape, scale_factor = preprocess(image_path)
    _feed(predictor, img_data, im_shape, scale_factor)
    boxes, num = _run(predictor)
    results = postprocess(boxes, num, img.shape[:2])
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        visualize(img, results, os.path.join(output_dir, os.path.basename(image_path)))
    return results


def infer_camera(predictor, camera_id=0):
    cap = cv2.VideoCapture(camera_id)
    if not cap.isOpened():
        raise RuntimeError(f"无法打开摄像头 {camera_id}")
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        start = time.time()
        _, img_data, im_shape, scale_factor = preprocess_frame(frame)
        _feed(predictor, img_data, im_shape, scale_factor)
        boxes, num = _run(predictor)
        results = postprocess(boxes, num, frame.shape[:2])
        frame = visualize(frame, results)
        cv2.putText(frame, f"FPS: {1 / (time.time() - start):.1f}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 0), 2)
        cv2.imshow("Detection", frame)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    cap.release()
    cv2.destroyAllWindows()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="single", choices=["single", "batch", "camera"])
    p.add_argument("--image", default="./test.jpg")
    p.add_argument("--image_dir", default=None)
    p.add_argument("--output_dir", default="./output")
    p.add_argument("--camera_id", type=int, default=0)
    p.add_argument("--model_dir", default=Config.MODEL_DIR)
    p.add_argument("--conf_threshold", type=float, default=Config.CONF_THRESHOLD)
    args = p.parse_args()

    Config.MODEL_DIR = args.model_dir
    Config.CONF_THRESHOLD = args.conf_threshold

    predictor = load_model()
    if args.mode == "single":
        for r in infer_single(predictor, args.image, args.output_dir):
            print(f"{r['class_name']}: {r['score']:.3f} {r['bbox']}")
    elif args.mode == "batch":
        raise SystemExit("批量模式按 infer_single 循环即可")
    else:
        infer_camera(predictor, args.camera_id)
    return 0                          # 不要用 sys.exit()


if __name__ == "__main__":
    main()
```

## 未匹配到契约时的处理

若探针输出的不是 `(N, 6)` + `(N,)` 形态，**不要改这段骨架硬套**，回到 SKILL.md 第 2 步重新判定字段含义，只改 `postprocess` 与 `_run` 两处。
