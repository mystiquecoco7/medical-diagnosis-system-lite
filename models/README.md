# 模型权重未随本仓库分发

为控制仓库体积，两个权重文件已从代码仓库中剥离，需要时从完整版仓库取回放到本目录：

| 文件 | 用途 | 大小 | 下载 |
|---|---|---|---|
| `pneumonia_resnet18.pth` | ResNet18 整图肺炎分类分数 | 42.7 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/pneumonia_resnet18.pth |
| `best.pt` | YOLO 待复核区域定位 | 21.5 MB | https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/best.pt |

命令行获取：

```powershell
git clone https://github.com/mystiquecoco7/medical-diagnosis-system.git D:\code\mmads-full
Copy-Item D:\code\mmads-full\models\*.pt  .\models\ -Force
Copy-Item D:\code\mmads-full\models\*.pth .\models\ -Force
```

Windows PowerShell 直接下载（需能访问 GitHub）：

```powershell
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/best.pt" -OutFile ".\models\best.pt"
Invoke-WebRequest -Uri "https://github.com/mystiquecoco7/medical-diagnosis-system/raw/main/models/pneumonia_resnet18.pth" -OutFile ".\models\pneumonia_resnet18.pth"
```

放置后目录应如下，后端启动会自动加载：

```
models/
├── best.pt
├── pneumonia_resnet18.pth
└── README.md
```

缺少权重时后端仍可启动：ResNet 分数与 YOLO 定位会标记为不可用，纯文本主诉的关键词规则证据照常返回。也可用 `MMADS_MODEL_PATH` 指向其他位置的权重文件。报告会记录实际使用权重的 SHA-256 摘要，便于核对版本。
