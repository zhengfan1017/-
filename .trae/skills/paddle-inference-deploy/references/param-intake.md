# 参数收集：两轮问答布局

`AskUserQuestion` 的硬限制：单次最多 4 题，每题 2–4 个选项，`header` 不超过 12 字符，没有独立的文本输入框（自由输入只能由用户选"其他"后手打）。

因此 8 个参数拆成两轮。**先发第 1 轮，拿到答案后再发第 2 轮**，不要一次连发。

---

## 第 1 轮：运行环境

| # | header | 题干 | 选项 | 落到 |
|---|--------|------|------|------|
| 1 | 目标设备 | 推理在哪种设备上运行？ | GPU；CPU；自动检测 | `load_model()` 里 `enable_use_gpu` / `disable_gpu` |
| 2 | 运行模式 | 需要生成哪些运行模式？（可多选） | 单张图片；批量目录；摄像头 | `infer.py` 的 `--mode` 分支 |
| 3 | 置信度 | 置信度阈值取多少？ | 0.5（通用默认）；0.3（召回优先）；0.7（精度优先） | `Config.CONF_THRESHOLD` |
| 4 | 输出目录 | 检测结果图保存到哪？ | ./output；./results | `--output_dir` 默认值 |

第 2 题必须 `multiSelect: true`。

---

## 第 2 轮：模型参数

| # | header | 题干 | 选项 | 落到 |
|---|--------|------|------|------|
| 5 | 输入尺寸 | 模型输入尺寸是多少？（对应 `infer_cfg.yml` 的 `image_shape`） | 608×608；640×640；粘贴配置片段 | `Config.INPUT_SIZE` |
| 6 | 归一化 | 预处理归一化方式是哪种？ | ImageNet 均值方差；仅除以 255；粘贴配置片段 | `Config.MEAN` / `Config.STD` |
| 7 | 类别列表 | 检测类别按什么顺序？ | 粘贴 label_list.txt；手打 "person,hat" | `Config.CLASSES` |
| 8 | 模型目录 | 模型文件放在哪个目录？ | ./models；./weights | `Config.MODEL_DIR` |

第 5、6 题提供"粘贴配置片段"选项，是因为 `MEAN`/`STD` 是三元浮点数组，手打极易错位（把 0.485 写成 0.458 之类的错误无法自检）。用户选它时，直接请其粘贴：

```yaml
# infer_cfg.yml 片段
Preprocess:
  - Normalize:
      mean: [0.485, 0.456, 0.406]
      std: [0.229, 0.224, 0.225]
```

一次粘贴即可恒定填掉第 5、6 两题，甚至可连带第 7 题（`label_list.txt` 通常贴在同一条消息里）。**收到粘贴内容后，剩余题目直接跳过，不要再弹。**

---

## 去重判定

提问前先扫一遍信息源，命中即跳过：

| 信息源 | 可填掉的参数 |
|--------|-------------|
| 用户本轮消息 | 任意 |
| `infer_cfg.yml` | 输入尺寸、MEAN/STD、阈值（`NMS` 段的 `keep_top_k` 之外） |
| `label_list.txt` | 类别列表 |
| 已有 `config.py` | 全部 |
| `requirements.txt` | 设备倾向（`paddlepaddle-gpu` 存在则为 GPU 环境） |

`requirements.txt` 那条只作为提示线索，不替代提问——装了 GPU 版不等于用户要跑 GPU。

---

## 答案落盘示例

假设用户答：CPU、单张+摄像头、0.5、./output、640×640、ImageNet、`person,hat`、`./models`，则应产出：

```python
class Config:
    MODEL_DIR = "./models"                      # 显式常量，不留 getenv 兜底
    CONF_THRESHOLD = 0.5
    INPUT_SIZE = (640, 640)
    MEAN = [0.485, 0.456, 0.406]
    STD = [0.229, 0.224, 0.225]
    CLASSES = ["person", "hat"]
    COLORS = [(0, 255, 0), (0, 0, 255)]
```

并在 `load_model()` 中使用 `cfg.disable_gpu()`；`infer.py` 的 `--mode` 只保留 `single` 与 `camera` 分支，不生成 `batch`。

---

## 反例

| 做法 | 问题 |
|------|------|
| 只问 3 题，其余套默认 | 用户要回来手改 `config.py`，违背收集初衷 |
| 一次调用塞 8 题 | 超过 4 题上限，工具会截断或失败 |
| 把 MEAN/STD 拆成 6 个单值题 | 题量翻倍且易错位，不如粘贴 |
| 用户已说"640×640"仍弹第 5 题 | 违反去重规则，体验断裂 |
