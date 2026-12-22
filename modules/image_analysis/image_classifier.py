# modules/image_analysis/image_classifier.py
import os
import torch
import torch.nn as nn
import torch.nn.functional as F
from torchvision import models, transforms
from PIL import Image
import numpy as np
import cv2
from utils.logger import medical_log


class ChestPneumoniaClassifier:
    def __init__(self, model_path: str = None):
        if model_path is None:
            current_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.dirname(os.path.dirname(current_dir))
            model_path = os.getenv("MMADS_MODEL_PATH") or os.path.join(project_root, "models", "pneumonia_resnet18.pth")

        self.model_path = model_path
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.model = None
        self.is_ready = False
        self.gradients = None
        self.activations = None
        
        # 定义标准的 PyTorch 预处理张量转换
        self.transform = transforms.Compose([
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        
        self._load_weights()

    def _load_weights(self):
        """加载训练好的神经网络权重"""
        if not os.path.exists(self.model_path):
            medical_log(f"❌ 错误：未在 [{self.model_path}] 找到权重文件！", "error")
            medical_log("请先训练模型并放到 models/ 目录下", "error")
            self.is_ready = False
            return
            
        try:
            # 初始化标准的 resnet18 结构
            self.model = models.resnet18(pretrained=False)
            # 适配二分类任务 (0: 正常, 1: 肺炎)
            num_ftrs = self.model.fc.in_features
            self.model.fc = nn.Linear(num_ftrs, 2)
            
            # 加载权重
            state_dict = torch.load(self.model_path, map_location=self.device)
            self.model.load_state_dict(state_dict)
            self.model.to(self.device)
            self.model.eval()
            
            # 注册 Grad-CAM 钩子
            self._register_hooks()
            
            self.is_ready = True
            medical_log("✅ PyTorch ResNet18 医学影像核心权重加载成功！", "info")
        except Exception as e:
            medical_log(f"❌ 权重文件加载失败: {e}", "error")
            self.is_ready = False

    def _register_hooks(self):
        """注册 Grad-CAM 所需的钩子函数"""
        # 获取 ResNet18 的最后一个卷积层 (layer4)
        target_layer = self.model.layer4[-1]
        
        # 前向钩子：保存特征图
        def forward_hook(module, input, output):
            self.activations = output.detach()
        
        # 反向钩子：保存梯度
        def backward_hook(module, grad_input, grad_output):
            self.gradients = grad_output[0].detach()
        
        target_layer.register_forward_hook(forward_hook)
        target_layer.register_backward_hook(backward_hook)

    def predict_pneumonia_score(self, preprocessed_img_array) -> float:
        """输入预处理后的 numpy 数组，返回肺炎的概率百分比"""
        if not self.is_ready:
            raise RuntimeError("模型未加载，请确保 models/pneumonia_resnet18.pth 存在且有效")
            
        try:
            # 1. 转换格式并添加 Batch 维度
            pil_img = Image.fromarray((preprocessed_img_array * 255).astype('uint8'))
            tensor_img = self.transform(pil_img).unsqueeze(0).to(self.device)
            
            # 2. 神经网络前向推理（需要保留梯度用于 Grad-CAM）
            tensor_img.requires_grad_(True)
            
            # 清除之前的梯度
            if self.gradients is not None:
                self.gradients = None
            if self.activations is not None:
                self.activations = None
            
            # 前向传播
            outputs = self.model(tensor_img)
            probabilities = torch.softmax(outputs, dim=1)
            pneumonia_prob = probabilities[0][1].item()
            
            real_score = round(pneumonia_prob * 100.0, 2)
            medical_log(f"[PyTorch真实推理] 核心模型计算肺炎概率: {real_score}%", "info")
            return real_score
            
        except Exception as e:
            medical_log(f"❌ PyTorch 核心推理发生异常: {e}", "error")
            raise RuntimeError(f"推理失败: {e}")

    def generate_heatmap(self, preprocessed_img_array, target_class=1) -> np.ndarray:
        """
        生成 Grad-CAM 热力图
        
        Args:
            preprocessed_img_array: 预处理后的图片数组
            target_class: 目标类别 (0=正常, 1=肺炎)
        
        Returns:
            heatmap: 归一化的热力图 (0~1)
        """
        if not self.is_ready:
            raise RuntimeError("模型未加载，请确保 models/pneumonia_resnet18.pth 存在且有效")
        
        try:
            # 转换图片
            pil_img = Image.fromarray((preprocessed_img_array * 255).astype('uint8'))
            tensor_img = self.transform(pil_img).unsqueeze(0).to(self.device)
            tensor_img.requires_grad_(True)
            
            # 清除之前的梯度
            if self.gradients is not None:
                self.gradients = None
            if self.activations is not None:
                self.activations = None
            
            # 前向传播
            outputs = self.model(tensor_img)
            
            # 计算目标类别的梯度
            self.model.zero_grad()
            class_score = outputs[0][target_class]
            class_score.backward()
            
            # 获取梯度权重
            gradients = self.gradients  # [batch, channels, h, w]
            activations = self.activations  # [batch, channels, h, w]
            
            if gradients is None or activations is None:
                raise RuntimeError("Grad-CAM 钩子未捕获到梯度或激活值")
            
            # 计算每个通道的权重（全局平均池化）
            pooled_gradients = torch.mean(gradients, dim=[0, 2, 3])
            
            # 加权特征图
            for i in range(pooled_gradients.size(0)):
                activations[0, i, :, :] *= pooled_gradients[i]
            
            # 生成热力图
            heatmap = torch.mean(activations, dim=1).squeeze().cpu().numpy()
            heatmap = np.maximum(heatmap, 0)
            
            # 归一化到 0-1
            if heatmap.max() - heatmap.min() > 0:
                heatmap = (heatmap - heatmap.min()) / (heatmap.max() - heatmap.min() + 1e-8)
            else:
                heatmap = np.zeros_like(heatmap)
            
            # 在 generate_heatmap 方法末尾，return 之前加
            medical_log(f"[Grad-CAM] 热力图统计: max={heatmap.max():.4f}, min={heatmap.min():.4f}, mean={heatmap.mean():.4f}", "info")
            medical_log(f"[Grad-CAM] 热力图左上角 5x5: {heatmap[:5, :5]}", "info")
            medical_log(f"[Grad-CAM] 热力图中心 5x5: {heatmap[110:115, 110:115]}", "info")

            return heatmap
            
        except Exception as e:
            medical_log(f"❌ Grad-CAM 生成失败: {e}", "error")
            # 返回空白热力图
            h, w = preprocessed_img_array.shape[:2]
            return np.zeros((h, w))

    def overlay_heatmap_on_image(self, original_img_array: np.ndarray, heatmap: np.ndarray, alpha: float = 0.5) -> np.ndarray:
        """
        将热力图叠加到原始图片上
        
        Args:
            original_img_array: 原始图片 (H, W, 3) 或 (H, W) 灰度图
            heatmap: 热力图 (H, W)
            alpha: 透明度 (0~1)
        
        Returns:
            overlay: 叠加后的彩色图片 (H, W, 3)
        """
        # 确保原始图片是彩色
        if len(original_img_array.shape) == 2:
            original_img = cv2.cvtColor(original_img_array, cv2.COLOR_GRAY2BGR)
        else:
            original_img = original_img_array.copy()
            if original_img.shape[2] == 1:
                original_img = cv2.cvtColor(original_img, cv2.COLOR_GRAY2BGR)
            elif original_img.shape[2] == 4:
                original_img = cv2.cvtColor(original_img, cv2.COLOR_RGBA2BGR)
        
        # 缩放到原图大小
        heatmap_resized = cv2.resize(heatmap, (original_img.shape[1], original_img.shape[0]))
        
        # 转为彩色热力图 (JET配色)
        heatmap_colored = cv2.applyColorMap(np.uint8(255 * heatmap_resized), cv2.COLORMAP_JET)
        
        # 叠加到原图
        overlay = cv2.addWeighted(original_img, 1 - alpha, heatmap_colored, alpha, 0)
        
        return overlay

    def get_heatmap_base64(self, preprocessed_img_array, original_img_array=None, target_class=1) -> str:
        import base64
        
        try:
            heatmap = self.generate_heatmap(preprocessed_img_array, target_class)
            
            if heatmap is None or heatmap.max() < 0.01:
                medical_log("⚠️ 热力图无效，跳过生成", "warning")
                return ""
            
            # 始终使用预处理图片（224x224）叠加，确保热力图正确显示
            # 因为 Grad-CAM 是在 224x224 上生成的，叠加到 224x224 上位置才正确
            original_img = np.clip(preprocessed_img_array * 255, 0, 255).astype(np.uint8)
            
            # 确保是彩色
            if len(original_img.shape) == 2:
                original_img = cv2.cvtColor(original_img, cv2.COLOR_GRAY2BGR)
            elif original_img.shape[2] == 1:
                original_img = cv2.cvtColor(original_img, cv2.COLOR_GRAY2BGR)
            
            # 热力图叠加到 224x224 图片上
            heatmap_resized = cv2.resize(heatmap, (224, 224))
            heatmap_colored = cv2.applyColorMap(np.uint8(255 * heatmap_resized), cv2.COLORMAP_JET)
            overlay = cv2.addWeighted(original_img, 0.6, heatmap_colored, 0.4, 0)

            # 放大到 448x448 提升前端展示清晰度（2x 无损放大）
            overlay = cv2.resize(overlay, (448, 448), interpolation=cv2.INTER_CUBIC)

            # 编码
            _, buffer = cv2.imencode('.png', overlay)
            img_base64 = base64.b64encode(buffer).decode('utf-8')
            return f"data:image/png;base64,{img_base64}"
            
        except Exception as e:
            medical_log(f"❌ 热力图 Base64 生成失败: {e}", "error")
            import traceback
            traceback.print_exc()
            return ""
