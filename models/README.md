# 模型权重未随本仓库分发

为控制仓库体积，四个权重文件已从代码仓库中剥离，需要时从完整版仓库取回放到本目录：

| 文件 | 用途 | 大小 | 下载 |
|---|---|---|---|
| `pneumonia_resnet18.pth` | ResNet18 整图肺炎分类分数 | 42.7 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/pneumonia_resnet18.pth |
| `chestx10_v1.pt` | YOLO 十类胸部异常检测（优先加载） | 21.5 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/chestx10_v1.pt |
| `best.pt` | YOLO 单类待复核区域定位（回退） | 21.5 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/best.pt |
| `regional_fusion_v1.pt` | 区域-主诉交叉注意力融合权重 | 0.4 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/regional_fusion_v1.pt |

命令行获取（一次拿全四个）：

```powershell
git clone https://github.com/mystiquecoco7/medical-diagnosis-system.git D:\code\mmads-full
Copy-Item D:\code\mmads-full\models\*.pt  .\models\ -Force
Copy-Item D:\code\mmads-full\models\*.pth .\models\ -Force
```

Windows PowerShell 直接下载（需能访问 GitHub）：

```powershell
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/pneumonia_resnet18.pth" -OutFile ".\models\pneumonia_resnet18.pth"
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/chestx10_v1.pt" -OutFile ".\models\chestx10_v1.pt"
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/best.pt" -OutFile ".\models\best.pt"
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/regional_fusion_v1.pt" -OutFile ".\models\regional_fusion_v1.pt"
```

放置后目录应如下，后端启动会自动加载：

```
models/
├── pneumonia_resnet18.pth
├── chestx10_v1.pt
├── best.pt
├── regional_fusion_v1.pt
└── README.md
```

加载顺序与降级：`yolo_detector.py` 先找 `chestx10_v1.pt`（十类），找不到再退回 `best.pt`（单类）；`regional_fusion.py` 默认读 `regional_fusion_v1.pt`。缺少权重时后端仍可启动：ResNet 分数与 YOLO 定位标记为不可用，纯文本主诉的关键词规则证据照常返回，区域融合自动跳过。

可用环境变量指向其他位置：`MMADS_MODEL_PATH`（ResNet18 权重）、`MMADS_FUSION_MODEL_PATH`（区域融合权重）。报告会记录实际使用权重的 SHA-256 摘要，便于核对版本。
