# 坑清单：症状 → 原因 → 修法

## 1. 检测框整体偏移（飞到画面外）

**症状**：框完整地画在画面某个角落或天空区域，尺寸看着还算合理，就是位置不对。

**原因**：对已经是原图坐标的框再做了一次缩放还原。

```python
# 错误：双重缩放
x1 = int(box[2] * scale_factor[0][1])
y1 = int(box[3] * scale_factor[0][0])
```

**修法**：先按 output-contract.md 判断坐标空间，已还原就直接取用。

```python
x1 = max(0, int(box[2]))
y1 = max(0, int(box[3]))
x2 = min(w - 1, int(box[4]))
y2 = min(h - 1, int(box[5]))
```

---

## 2. `index N is out of bounds for axis 0 with size N`

**症状**：单目标图片正常，多目标图片必崩，报错形如 `index 6 is out of bounds for axis 0 with size 6`。

**原因**：把 `(N, 6)` 当成一维扁平数组，先取首行再用 `i * 6` 偏移。

```python
# 错误：只取第一行，第二行就拿到行外去了
boxes_data = boxes[0]
for i in range(num):
    cls_id = int(boxes_data[i * 6])
```

**修法**：按行取。

```python
for i in range(num):
    box = boxes[i]
    cls_id = int(box[0])
```

**排查技巧**：只要"单目标成功、多目标失败"，优先怀疑所有写了固定下标的循环。

---

## 3. 只画出第一个目标

**症状**：图里两个目标只框住一个，且不报错。

**原因**：`num_detections` 被当成标量或多维数组处理，取到了错误的值；或直接用了 `boxes[0]`。

**修法**：

```python
num = int(num_detections[0]) if hasattr(num_detections, "__len__") else int(num_detections)
if num == 0:
    return []
```

---

## 4. 结果全被过滤

**症状**：能跑通，但输出 0 个目标。

**原因**：阈值 0.5 对当前模型偏高；或分数字段取错（拿到了坐标值当分数）。

**修法**：临时把阈值降到 0.05，把每个框的 `score` 打出来看分布，再定值。同时核对字段下标。

---

## 5. Jupyter 中 `exit()` 打断内核

**症状**：Notebook 跑完推理后内核死掉或抛 `SystemExit`。

**修法**：`main()` 用 `return 0` 表达退出码，不要调用 `sys.exit()`。

---

## 6. 相对路径找不到模型

**症状**：`FileNotFoundError`，但模型文件明明在。

**原因**：`./models` 相对的是**当前工作目录**（Jupyter 的 cwd），不是 `infer.py` 所在目录。

**修法**：用 `os.path.dirname(os.path.abspath(__file__))` 拼接默认路径，或让用户显式传 `--model_dir`。

---

## 7. 摄像头模式在云端无窗口

**症状**：`cv2.imshow` 报错或程序无声卡住。

**原因**：云端环境没有显示服务。

**修法**：说明该类模式需本地运行；云端可用逐帧写图的调试方式代替。

---

## 8. 每帧都落盘导致摄像头卡顿

**症状**：摄像头模式 FPS 极低。

**原因**：为复用"传路径"的预处理函数，每帧先 `cv2.imwrite` 到 `/tmp` 再读回。

**修法**：预处理函数拆成 `preprocess_path()` 和 `preprocess_frame(frame)`，摄像头直接吃内存帧。
