---
name: "paddle-inference-deploy"
description: "Writes Paddle Inference code for exported PaddleDetection models (config/preprocess/postprocess/visualize/infer). Invoke when deploying .pdmodel, or debugging 检测框偏移 / 输出维度报错 / 推理输出格式."
---

# Paddle Inference 推理部署

面向**已经导出为 Paddle Inference 格式**（`model.pdmodel` + `model.pdiparams`）的 PaddleDetection 模型，写出可运行的推理程序。

## 何时使用

- 拿到 `infer_cfg.yml` / `label_list.txt`，要写推理代码，但**手上没有模型文件、也没有 GPU 环境**
- 推理程序跑通了但**检测框位置不对**
- 后处理报错，例如 `index 6 is out of bounds for axis 0 with size 6`
- 要把单张图片推理扩成批量或摄像头模式

不适用：训练、导出模型、PaddleSeg/PaddleOCR 等其他套件（流程类似但后处理差异大，不要硬套）。

---

## 铁律

> **先探针，后写码。**

产出代码之前，必须先拿到真实的输出张量形状。凭记忆猜输出格式是本类任务唯一的系统性错误来源——猜错一次，后面所有坐标换算和循环逻辑全错，且表象是"框画歪了"这种难以归因的现象。

无法运行模型时（无模型文件/无环境），**在代码里内置运行时探针**，让用户跑一次把输出贴回来，再定稿后处理。

```bash
python scripts/probe_outputs.py ./models/model.pdmodel ./models/model.pdiparams
```

---

## 参数收集（硬门禁）

生成代码前必须收齐 8 个参数。两条规则不可放宽：

1. **已给的不再问**：用户消息、`infer_cfg.yml`、`label_list.txt`、仓库里已有的 `config.py` 中已经出现的参数，直接采用并跳过对应提问。
2. **缺一项即停**：参数不齐时**禁止**生成代码，**禁止**用通用默认值填空。宁可多问一轮，也不要产出需要用户事后逐行手改的文件。

收集用 `AskUserQuestion`，单次上限 4 题，分两轮执行。题干、选项，以及每个答案落到 `config.py` 的哪个字段，见 [param-intake.md](references/param-intake.md)。

| 轮次 | 参数 |
|------|------|
| 第 1 轮 | 目标设备、运行模式（多选）、置信度阈值、输出目录 |
| 第 2 轮 | 输入尺寸、归一化方式、类别列表、模型目录 |

`MEAN` / `STD` / `CLASSES` 属于数组与列表，塞不进选项卡片，优先请用户直接粘贴 `infer_cfg.yml` 的 `Normalize` 段和 `label_list.txt` 内容；用户选择"其他"手打时，必须原样录入，不得自行补全或截断。

用户明确说"别问了，用默认值"时，不要静默套默认值——把 8 项默认值列成清单让用户一次性确认，再继续。

---

## 六步流程

### 第 0 步：收集参数

按上一节执行。参数确认后写进 `config.py` 的显式常量，不要留 `os.getenv` 兜底——兜底值会让用户误以为配置已生效。

### 第 1 步：确认输入契约

标准 PaddleDetection 导出模型是 **3 输入**：

| 节点名 | shape | dtype | 含义 |
|--------|-------|-------|------|
| `image` | `[1, 3, H, W]` | float32 | 归一化后的图像，CHW 布局 |
| `im_shape` | `[1, 2]` | float32 | 预处理后的尺寸 `[[H, W]]` |
| `scale_factor` | `[1, 2]` | float32 | 缩放比 `[[H/H0, W/W0]]` |

用 `predictor.get_input_names()` 核对，**按名字匹配填充，不要按顺序下标填充**。

### 第 2 步：探针确认输出契约

必须先打印：节点名、`shape`、`dtype`、前几个值。

判断规则：

| 形状 | 通常是 | 处理方式 |
|------|--------|----------|
| `(N, 6)` | 检测框 `[cls_id, score, x1, y1, x2, y2]` | 按行遍历 |
| `(N,)` / `(1,)` | 检测数量 N | 取 `int(v[0])` 作为循环上界 |
| `(1, N, 6)` | 带 batch 维的框 | `squeeze(0)` 后再按行遍历 |

详细对照与实测样例见 [output-contract.md](references/output-contract.md)。

### 第 3 步：写后处理

三条约束，缺一不可：

1. **坐标不再二次缩放**：`multiclass_nms3_*` 输出的框通常**已经是原图坐标**，直接 `int()` 裁剪到 `[0, w-1] × [0, h-1]` 即可。
2. **按行取框**：`box = boxes[i]`，字段是 `box[0..5]`。
3. **循环上界来自数量张量**：`for i in range(int(num[0]))`，不要用 `boxes.shape[0]` 之外的臆测值。

### 第 4 步：拆分模块

按 `config / preprocess / postprocess / visualize / infer` 五件套拆分，`infer` 里提供 `single / batch / camera` 三种模式。完整骨架见 [skeleton.md](references/skeleton.md)。

### 第 5 步：交付前三项自检

- [ ] `python infer.py --mode single --image xxx.jpg` 能跑通，控制台打印检测数量与类别
- [ ] 输出图里框落在目标上，不是偏上/偏移/缩成一团
- [ ] 换一张**多目标**图片仍不报错（这是索引越界的高发场景）
- [ ] `config.py` 里的 8 个参数与用户答复逐项一致，没有残留的兜底默认值

---

## 高频坑

完整清单（症状 → 原因 → 修法）见 [pitfalls.md](references/pitfalls.md)。最容易犯的四个：

| 症状 | 原因 |
|------|------|
| 框飞到画面上方/左上角 | 对已是原图坐标的框又乘了 `scale_factor` |
| `index 6 is out of bounds for axis 0 with size 6` | 把 `(N, 6)` 当成扁平数组，`i * 6` 越界 |
| 只画出第一个框 | 循环上界或取框方式写成只取首行 |
| 所有检测结果被过滤掉 | 阈值用了 0.5 而模型实际分数分布偏低；先打印分数再定阈值 |

## 环境注意

- Jupyter / 云端 IDE 中 `sys.exit()` / `exit()` 会打断内核，主程序结尾用 `return 0` + `if __name__ == "__main__": main()`
- Notebook 里带参调用：`%run infer.py --mode single --image ./test.jpg`
- 摄像头模式依赖 `cv2.imshow`，云端环境无法显示窗口，需在本地运行
- 相对路径 `./models` 相对的是**当前工作目录**，不是脚本所在目录
