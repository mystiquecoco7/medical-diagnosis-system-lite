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
from modules.diagnosis_engine.regional_fusion import resnet_grid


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
            
            self.is_ready = True
            medical_log("✅ PyTorch ResNet18 医学影像核心权重加载成功！", "info")
        except Exception as e:
            medical_log(f"❌ 权重文件加载失败: {e}", "error")
            self.is_ready = False

    def predict_pneumonia_score(self, preprocessed_img_array) -> float:
        """输入预处理后的 numpy 数组，返回肺炎的概率百分比"""
        score, _ = self.predict_with_grid(preprocessed_img_array)
        return score

    def predict_with_grid(self, preprocessed_img_array):
        """Return a binary reference score and the spatial features from the same pass."""
        if not self.is_ready:
            raise RuntimeError("模型未加载，请确保 models/pneumonia_resnet18.pth 存在且有效")
            
        try:
            # 1. 转换格式并添加 Batch 维度
            pil_img = Image.fromarray((preprocessed_img_array * 255).astype('uint8'))
            tensor_img = self.transform(pil_img).unsqueeze(0).to(self.device)
            
            with torch.no_grad():
                grid = resnet_grid(self.model, tensor_img)
                outputs = self.model.fc(self.model.avgpool(grid).flatten(1))
                pneumonia_prob = torch.softmax(outputs, dim=1)[0, 1].item()

            real_score = round(pneumonia_prob * 100.0, 2)
            medical_log(f"[PyTorch真实推理] 核心模型计算肺炎概率: {real_score}%", "info")
            return real_score, grid
            
        except Exception as e:
            medical_log(f"❌ PyTorch 核心推理发生异常: {e}", "error")
            raise RuntimeError(f"推理失败: {e}")

    def generate_heatmap(self, preprocessed_img_array, target_class=1) -> np.ndarray:
        """Calculate the positive Grad-CAM response for the requested class."""
        if not self.is_ready:
            raise RuntimeError("ResNet18 模型未加载")
        features = []
        hook = self.model.layer4[-1].register_forward_hook(lambda _module, _inputs, output: features.append(output))
        try:
            with torch.enable_grad():
                image = Image.fromarray((preprocessed_img_array * 255).astype('uint8'))
                tensor = self.transform(image).unsqueeze(0).to(self.device).requires_grad_(True)
                logits = self.model(tensor)
                activations = features[0]
                gradients, = torch.autograd.grad(logits[:, target_class].sum(), activations)
                weights = gradients.mean(dim=(2, 3), keepdim=True)
                heatmap = (weights * activations).sum(dim=1).relu().detach().squeeze(0).cpu().numpy()
            peak = float(heatmap.max())
            if not np.isfinite(heatmap).all() or peak <= 1e-8:
                return np.zeros_like(heatmap)
            return heatmap / peak
        except Exception as exc:
            medical_log(f"Grad-CAM 生成失败: {exc}", "error")
            return np.zeros(preprocessed_img_array.shape[:2], dtype=np.float32)
        finally:
            hook.remove()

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
        opacity = (alpha * np.clip(heatmap_resized, 0, 1))[..., None]
        overlay = (original_img * (1 - opacity) + heatmap_colored * opacity).astype(np.uint8)
        
        return overlay

    def get_heatmap_base64(self, preprocessed_img_array, original_img_array=None, target_class=1) -> str:
        """Render classifier attention over the source image, preserving its proportions."""
        import base64

        heatmap = self.generate_heatmap(preprocessed_img_array, target_class)
        if not np.isfinite(heatmap).all() or heatmap.max() < 0.01:
            return ""
        image = original_img_array
        if image is None:
            image = cv2.cvtColor(np.clip(preprocessed_img_array * 255, 0, 255).astype(np.uint8), cv2.COLOR_RGB2BGR)
        h, w = image.shape[:2]
        scale = min(1.0, 1024 / max(h, w))
        if scale < 1:
            image = cv2.resize(image, (max(1, round(w*scale)), max(1, round(h*scale))))
        overlay = self.overlay_heatmap_on_image(image, heatmap, alpha=0.55)
        encoded, buffer = cv2.imencode('.png', overlay)
        return f"data:image/png;base64,{base64.b64encode(buffer).decode('utf-8')}" if encoded else ""
