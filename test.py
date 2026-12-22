import os
import torch
import torch.nn as nn
from torchvision import datasets, transforms, models
from torch.utils.data import DataLoader
from sklearn.metrics import accuracy_score, precision_score, recall_score, f1_score, confusion_matrix, roc_auc_score, brier_score_loss
from modules.image_analysis.image_processor import prepare_chest_image, PREPROCESS_PROFILE

def evaluate_model():
    # 1. 数据路径
    data_dir = os.getenv("MMADS_DATA_DIR", "./data/raw")
    model_path = os.getenv("MMADS_MODEL_PATH", "./models/pneumonia_resnet18.pth")
    print(f"预处理配置: {PREPROCESS_PROFILE}")
    
    # 2. 数据预处理
    data_transforms = {
        'test': transforms.Compose([
            transforms.Lambda(prepare_chest_image),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225])
        ]),
    }
    
    # 3. 加载测试集
    test_dataset = datasets.ImageFolder(os.path.join(data_dir, 'test'), data_transforms['test'])
    if test_dataset.class_to_idx != {"NORMAL": 0, "PNEUMONIA": 1}:
        raise ValueError("测试集必须为 NORMAL/PNEUMONIA 二分类目录")
    test_loader = DataLoader(test_dataset, batch_size=32, shuffle=False)
    
    print(f"测试集样本量: {len(test_dataset)}")
    print(f"分类: {test_dataset.class_to_idx}")
    
    # 4. 加载模型
    device = torch.device("cuda:0" if torch.cuda.is_available() else "cpu")
    print(f"使用设备: {device}")
    
    model = models.resnet18(pretrained=False)
    num_ftrs = model.fc.in_features
    model.fc = nn.Linear(num_ftrs, 2)
    
    if not os.path.exists(model_path):
        print(f"❌ 模型文件不存在: {model_path}")
        return
    
    state_dict = torch.load(model_path, map_location=device)
    model.load_state_dict(state_dict)
    model = model.to(device)
    model.eval()
    print(f"✅ 模型加载成功: {model_path}")
    
    # 5. 评估
    print("\n===== 开始在测试集上评估 =====")
    all_preds = []
    all_labels = []
    all_scores = []
    
    with torch.no_grad():
        for inputs, labels in test_loader:
            inputs, labels = inputs.to(device), labels.to(device)
            outputs = model(inputs)
            _, preds = torch.max(outputs, 1)
            all_preds.extend(preds.cpu().numpy())
            all_labels.extend(labels.cpu().numpy())
            all_scores.extend(torch.softmax(outputs, dim=1)[:, 1].cpu().numpy())
    
    # 计算指标
    accuracy = accuracy_score(all_labels, all_preds)
    precision = precision_score(all_labels, all_preds, average='weighted')
    recall = recall_score(all_labels, all_preds, average='weighted')
    f1 = f1_score(all_labels, all_preds, average='weighted')
    
    print(f"\n✅ 准确率 (Accuracy): {accuracy:.4f}")
    print(f"✅ 精确率 (Precision): {precision:.4f}")
    print(f"✅ 召回率 (Recall): {recall:.4f}")
    print(f"✅ F1分数: {f1:.4f}")
    
    # 混淆矩阵
    cm = confusion_matrix(all_labels, all_preds, labels=[0, 1])
    tn, fp, fn, tp = cm.ravel()
    print(f"灵敏度: {tp / (tp + fn):.4f}" if tp + fn else "灵敏度: 无法计算")
    print(f"特异度: {tn / (tn + fp):.4f}" if tn + fp else "特异度: 无法计算")
    if len(set(all_labels)) == 2:
        print(f"ROC-AUC: {roc_auc_score(all_labels, all_scores):.4f}")
    print(f"Brier 分数: {brier_score_loss(all_labels, all_scores):.4f}")
    print(f"\n混淆矩阵:")
    print(f"           预测正常  预测肺炎")
    print(f"实际正常:    {cm[0][0]:<6}    {cm[0][1]:<6}")
    print(f"实际肺炎:    {cm[1][0]:<6}    {cm[1][1]:<6}")

if __name__ == '__main__':
    evaluate_model()
