"""打印 Paddle Inference 模型的输入/输出契约。

用法:
    python probe_outputs.py ./models/model.pdmodel ./models/model.pdiparams
    python probe_outputs.py ./models/model.pdmodel ./models/model.pdiparams --cpu

只做探针，不写后处理逻辑。把输出贴回来后再定后处理实现。
"""

import sys

import numpy as np
from paddle.inference import Config, create_predictor


def build_predictor(model_file, params_file, use_gpu=True):
    cfg = Config(model_file, params_file)
    if use_gpu:
        cfg.enable_use_gpu(100, 0)
    else:
        cfg.disable_gpu()
    cfg.disable_glog_info()
    cfg.switch_ir_optim(True)
    cfg.enable_memory_optim()
    return create_predictor(cfg)


def make_default_inputs(size=(608, 608)):
    """标准 PaddleDetection 三输入的占位数据。"""
    h, w = size
    return {
        "image": np.zeros((1, 3, h, w), dtype=np.float32),
        "im_shape": np.array([[h, w]], dtype=np.float32),
        "scale_factor": np.array([[1.0, 1.0]], dtype=np.float32),
    }


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 1

    model_file, params_file = sys.argv[1], sys.argv[2]
    use_gpu = "--cpu" not in sys.argv

    predictor = build_predictor(model_file, params_file, use_gpu)
    feed = make_default_inputs()

    print("== 输入节点 ==")
    for name in predictor.get_input_names():
        handle = predictor.get_input_handle(name)
        if name in feed:
            handle.copy_from_cpu(feed[name])
            print(f"  {name}: 已填充 shape={feed[name].shape}")
        else:
            print(f"  {name}: 未识别的输入名，需要自行确认填充内容")

    predictor.run()

    print("\n== 输出契约 ==")
    for i, name in enumerate(predictor.get_output_names()):
        data = predictor.get_output_handle(name).copy_to_cpu()
        flat = data.reshape(-1)
        print(f"\n[{i}] {name}")
        print(f"  shape={data.shape} dtype={data.dtype} ndim={data.ndim}")
        print(f"  前 {min(8, flat.size)} 个值: {flat[:8]}")

    print("\n判读提示:")
    print("  (N, 6) 通常是 [cls_id, score, x1, y1, x2, y2]")
    print("  (N,) 或 (1,) 通常是检测数量")
    print("  坐标是否已是原图坐标，需拿 unmistakable 目标的数值与图片尺寸对比")
    return 0


if __name__ == "__main__":
    main()
