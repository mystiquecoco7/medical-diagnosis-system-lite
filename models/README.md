# 模型权重

四个权重文件已随本仓库一同分发，克隆后即可直接运行，无需额外下载：

| 文件 | 用途 | 大小 |
|---|---|---|
| `pneumonia_resnet18.pth` | ResNet18 整图肺炎分类分数（辅诊主模型） | 42.7 MB |
| `chestx10_v1.pt` | YOLO 十类胸部异常检测（优先加载） | 21.5 MB |
| `best.pt` | YOLO 单类待复核区域定位（`chestx10_v1.pt` 缺失时回退） | 21.5 MB |
| `regional_fusion_v1.pt` | 区域-主诉交叉注意力融合权重 | 0.4 MB |

加载顺序与降级：`yolo_detector.py` 先找 `chestx10_v1.pt`（十类），找不到再退回 `best.pt`（单类）；`regional_fusion.py` 默认读 `regional_fusion_v1.pt`；`image_classifier.py` 读 `pneumonia_resnet18.pth`。任一权重缺失时后端仍可启动，只把对应能力标记为不可用，纯文本主诉的关键词规则证据照常返回。

可用环境变量指向其他位置的权重：`MMADS_MODEL_PATH`（ResNet18 权重）、`MMADS_FUSION_MODEL_PATH`（区域融合权重）。

报告会记录实际使用权重的 SHA-256 摘要，便于核对版本。注意：权重文件已在 Git 历史中，替换新版本会继续增加仓库体积；如后续频繁迭代权重，建议改用 Git LFS 或外部存储。
