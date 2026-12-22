# modules/image_analysis/image_processor.py
import cv2
import numpy as np
import os
from PIL import Image

PREPROCESS_PROFILE = os.getenv("MMADS_PREPROCESS_PROFILE", "clahe_gray_v1")
if PREPROCESS_PROFILE not in {"clahe_gray_v1", "rgb_resize_v1"}:
    raise ValueError("Unsupported MMADS_PREPROCESS_PROFILE")


def prepare_chest_image(image):
    """Identical deterministic preprocessing for training, evaluation and inference."""
    rgb = image.convert("RGB")
    if PREPROCESS_PROFILE == "rgb_resize_v1":
        return rgb.resize((224, 224), Image.Resampling.BILINEAR)
    gray = cv2.cvtColor(np.asarray(rgb), cv2.COLOR_RGB2GRAY)
    enhanced = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8)).apply(gray)
    resized = cv2.resize(enhanced, (224, 224))
    return Image.fromarray(resized).convert("RGB")

class MedicalImageProcessor:
    """医学图像预处理层 - 专攻胸部X光片特征增强"""
    

    @staticmethod
    def preprocess_chest_xray(image_path: str) -> np.ndarray:
        """
        读取图片并执行当前训练/评估共用的预处理配置。
        """
        with Image.open(image_path) as image:
            return np.asarray(prepare_chest_image(image), dtype=np.float32) / 255.0
