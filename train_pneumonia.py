import os
import copy
import torch
import torch.nn as nn
import torch.optim as optim
from torchvision import datasets, transforms, models
from torch.utils.data import DataLoader
from modules.image_analysis.image_processor import prepare_chest_image, PREPROCESS_PROFILE
from utils.training_progress import training_progress

def train_model():
    # ==================== 1. 数据预处理与增强（优化版） ====================
    # 训练集：加入随机旋转和色彩抖动，增强泛化能力
    # 验证集：仅做尺寸调整和标准化，保证评估稳定性
    data_transforms = {
        'train': transforms.Compose([
            transforms.Lambda(prepare_chest_image),
            transforms.RandomRotation(degrees=15),         # 随机旋转 ±15°
            transforms.ColorJitter(brightness=0.1, contrast=0.1), # 轻微色彩抖动
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
        ]),
        'val': transforms.Compose([
            transforms.Lambda(prepare_chest_image),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
        ]),
    }

    # ==================== 2. 加载数据集 ====================
    data_dir = os.getenv("MMADS_DATA_DIR", "./data/raw/")
    print(f"预处理配置: {PREPROCESS_PROFILE}")
    
    # 检查数据目录是否存在，避免运行时报错
    if not os.path.exists(data_dir):
        raise FileNotFoundError(f"错误：未找到数据目录 '{data_dir}'，请确保路径正确。")
    
    image_datasets = {
        'train': datasets.ImageFolder(os.path.join(data_dir, 'train'), data_transforms['train']),
        'val': datasets.ImageFolder(os.path.join(data_dir, 'val'), data_transforms['val'])
    }
    if any(dataset.class_to_idx != {"NORMAL": 0, "PNEUMONIA": 1} for dataset in image_datasets.values()):
        raise ValueError("训练与验证集必须采用 NORMAL=0、PNEUMONIA=1 的分类映射")
    
    dataloaders = {
        'train': DataLoader(image_datasets['train'], batch_size=32, shuffle=True, num_workers=2),
        'val': DataLoader(image_datasets['val'], batch_size=32, shuffle=False, num_workers=2)
    }

    print(f"训练集样本量: {len(image_datasets['train'])}，分类映射: {image_datasets['train'].class_to_idx}")
    print(f"验证集样本量: {len(image_datasets['val'])}")

    # ==================== 3. 构建模型（ResNet18） ====================
    model = models.resnet18(pretrained=True)
    # 替换最后的全连接层，适配二分类（0: 正常, 1: 肺炎）
    num_ftrs = model.fc.in_features
    model.fc = nn.Linear(num_ftrs, 2)

    # 利用 GPU 训练（若可用）
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    model = model.to(device)
    print(f"当前训练设备: {device}")

    # ==================== 4. 损失函数与优化器（优化版） ====================
    # 损失函数：交叉熵（可额外尝试添加标签平滑，此处保持简洁）
    criterion = nn.CrossEntropyLoss()
    
    # 优化器：采用 SGD + Nesterov 动量，并加入 L2 正则化（weight_decay）
    optimizer = optim.SGD(model.parameters(), lr=0.01, momentum=0.9, weight_decay=1e-4, nesterov=True)
    
    # 学习率调度：当验证损失连续 5 个 epoch 不再下降时，学习率减半
    scheduler = optim.lr_scheduler.ReduceLROnPlateau(optimizer, mode='min', factor=0.5, patience=5, verbose=True)

    # ==================== 5. 训练准备（早停与最佳模型追踪） ====================
    best_acc = 0.0
    best_model_wts = copy.deepcopy(model.state_dict())
    patience = 10          # 早停等待轮数
    trigger_times = 0      # 当前连续未提升轮数

    print("\n开始训练肺炎识别模型...\n")

    # ==================== 6. 训练主循环 ====================
    for epoch in range(100):  # 最大 100 轮，早停会提前终止
        # ---------- 训练阶段 ----------
        model.train()
        train_loss = 0.0
        train_corrects = 0

        for inputs, labels in dataloaders['train']:
            inputs, labels = inputs.to(device), labels.to(device)

            optimizer.zero_grad()
            outputs = model(inputs)
            loss = criterion(outputs, labels)
            loss.backward()
            optimizer.step()

            train_loss += loss.item() * inputs.size(0)
            _, preds = torch.max(outputs, 1)
            train_corrects += torch.sum(preds == labels.data)

        epoch_train_loss = train_loss / len(image_datasets['train'])
        epoch_train_acc = train_corrects.double() / len(image_datasets['train'])

        # ---------- 验证阶段 ----------
        model.eval()
        val_loss = 0.0
        val_corrects = 0

        with torch.no_grad():
            for inputs, labels in dataloaders['val']:
                inputs, labels = inputs.to(device), labels.to(device)
                outputs = model(inputs)
                loss = criterion(outputs, labels)

                val_loss += loss.item() * inputs.size(0)
                _, preds = torch.max(outputs, 1)
                val_corrects += torch.sum(preds == labels.data)

        epoch_val_loss = val_loss / len(image_datasets['val'])
        epoch_val_acc = val_corrects.double() / len(image_datasets['val'])

        # 打印本轮训练与验证指标
        training_progress("ResNet18 训练", epoch + 1, 100, f"验证准确率 {epoch_val_acc:.4f}", finished=True)
        print(f"  Train Loss: {epoch_train_loss:.4f} | Train Acc: {epoch_train_acc:.4f}")
        print(f"  Val   Loss: {epoch_val_loss:.4f} | Val   Acc: {epoch_val_acc:.4f}")

        # 动态调整学习率（基于验证损失）
        scheduler.step(epoch_val_loss)

        # ---------- 保存最佳模型 & 早停判断 ----------
        if epoch_val_acc > best_acc:
            best_acc = epoch_val_acc
            best_model_wts = copy.deepcopy(model.state_dict())
            trigger_times = 0  # 重置计数器
            print(f"  *** 验证集准确率提升至 {best_acc:.4f}，保存当前模型 ***")
        else:
            trigger_times += 1
            print(f"  验证集准确率未提升，连续未提升次数: {trigger_times}/{patience}")
            if trigger_times >= patience:
                print(f"\n早停触发！在第 {epoch+1} 轮停止训练。")
                break

    # ==================== 7. 加载最佳模型并保存至磁盘 ====================
    model.load_state_dict(best_model_wts)
    os.makedirs('./models', exist_ok=True)
    model_path = os.getenv("MMADS_TRAIN_OUTPUT", "./models/pneumonia_resnet18_best.pth")
    torch.save(model.state_dict(), model_path)

    print("\n" + "="*50)
    print(f"✅ 训练完成！最佳验证准确率: {best_acc:.4f}")
    print(f"✅ 最佳模型权重已保存至: {model_path}")
    print("="*50)

if __name__ == '__main__':
    train_model()
