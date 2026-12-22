# modules/image_analysis/yolo_detector.py
import base64
import os

import cv2

# 运行推理时不修改 Python 环境。依赖由 requirements.txt 管理。
os.environ.setdefault("YOLO_AUTOINSTALL", "false")
from ultralytics import YOLO

from utils.logger import medical_log

class PneumoniaDetector:
    def __init__(self, model_path=None):
        if model_path is None:
            # 自动找到项目根目录下的 models/best.pt
            current_dir = os.path.dirname(os.path.abspath(__file__))
            project_root = os.path.dirname(os.path.dirname(current_dir))
            model_path = os.path.join(project_root, "models", "best.pt")

        self.model_path = model_path
        self.model = None
        self.is_ready = False
        try:
            self.model = YOLO(model_path)
            self.is_ready = True
            medical_log("✅ YOLO肺炎检测模型加载成功！", "info")
        except Exception as e:
            medical_log(f"⚠️ YOLO模型加载失败（不影响基础工作流）: {e}", "warning")
    
    def detect_and_draw(self, image_path, conf=0.3):
        """
        单次读取、单次推理，同时返回结构化 Bounding Box 数据与 Base64 标注图
        """
        if not self.is_ready:
            return {"status": "unavailable", "boxes": [], "count": 0, "annotated_image": ""}
        
        # 1. 鲁棒性检查：读取图片
        img = cv2.imread(image_path)
        if img is None:
            medical_log(f"❌ YOLO检测失败：无法读取路径下的图片 {image_path}", "error")
            return {"status": "failed", "boxes": [], "count": 0, "annotated_image": ""}
        
        try:
            # 2. 仅执行一次推理
            # Preserve the regular threshold and retain a separate low-confidence tier.
            results = self.model(image_path, conf=min(conf, 0.15), verbose=False)
        except Exception as e:
            medical_log(f"❌ YOLO神经网络推理崩溃: {e}", "error")
            return {"status": "failed", "boxes": [], "count": 0, "annotated_image": ""}
        
        boxes = []
        candidates = []
        for r in results:
            if r.boxes is not None:
                for box in r.boxes:
                    xyxy = box.xyxy[0].cpu().numpy().tolist()
                    x1, y1, x2, y2 = int(xyxy[0]), int(xyxy[1]), int(xyxy[2]), int(xyxy[3])
                    confidence = float(box.conf[0].cpu().numpy())
                    
                    region = {
                        "x1": x1,
                        "y1": y1,
                        "x2": x2,
                        "y2": y2,
                        "confidence": confidence
                    }
                    (boxes if confidence >= conf else candidates).append(region)
        
        return {
            "status": "completed",
            "boxes": boxes,
            "count": len(boxes),
            "annotated_image": self.draw_regions(img, boxes),
            "candidate_boxes": candidates,
            "candidate_image": self.draw_regions(img, candidates, low_confidence=True),
        }

    @staticmethod
    def draw_regions(image, boxes, low_confidence=False):
        if not boxes:
            return ""
        h, w = image.shape[:2]
        scale = min(1.0, 1024 / max(h, w))
        preview = cv2.resize(image, (max(1, round(w*scale)), max(1, round(h*scale)))) if scale < 1 else image.copy()
        color = (35, 180, 255) if low_confidence else (40, 230, 40)
        for box in boxes:
            x1, y1, x2, y2 = [round(box[key]*scale) for key in ('x1','y1','x2','y2')]
            cv2.rectangle(preview, (x1,y1), (x2,y2), color, 2)
            label = f"Candidate {box['confidence']:.2f}" if low_confidence else f"YOLO {box['confidence']:.2f}"
            cv2.putText(preview, label, (x1, max(18,y1-7)), cv2.FONT_HERSHEY_SIMPLEX, .5, color, 1, cv2.LINE_AA)
        encoded, buffer = cv2.imencode('.png', preview)
        return f"data:image/png;base64,{base64.b64encode(buffer).decode('utf-8')}" if encoded else ""
    def generate_heatmap_from_boxes(self, image_path, boxes):
        """根据YOLO检测框生成热力图"""
        import numpy as np
        if not boxes:
            # 没有检测到病灶，返回空
            return ""
        
        # 读取图片尺寸
        img = cv2.imread(image_path)
        if img is None:
            return ""
        
        h, w = img.shape[:2]
        
        # 生成热力图：在框的位置创建高斯热斑
        heatmap = np.zeros((h, w), dtype=np.float32)
        
        for box in boxes:
            x1, y1, x2, y2 = box["x1"], box["y1"], box["x2"], box["y2"]
            conf = box["confidence"]
            
            # 计算框的中心
            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2
            radius = max((x2 - x1), (y2 - y1)) // 2
            
            # 创建高斯热斑
            for i in range(max(0, cy - radius), min(h, cy + radius)):
                for j in range(max(0, cx - radius), min(w, cx + radius)):
                    dist = ((i - cy) ** 2 + (j - cx) ** 2) ** 0.5
                    if dist < radius:
                        heatmap[i, j] = max(heatmap[i, j], conf * np.exp(-(dist ** 2) / (2 * (radius / 3) ** 2)))
        
        # 归一化
        if heatmap.max() > 0:
            heatmap = heatmap / heatmap.max()
        
        # 叠加热力图到原图
        if len(img.shape) == 2:
            img_color = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        else:
            img_color = img.copy()
        
        heatmap_colored = cv2.applyColorMap(np.uint8(255 * heatmap), cv2.COLORMAP_JET)
        overlay = cv2.addWeighted(img_color, 0.6, heatmap_colored, 0.4, 0)

        # 缩放至合适展示尺寸（最长边 512px，保持宽高比）
        h_out, w_out = overlay.shape[:2]
        max_side = max(h_out, w_out)
        if max_side > 512:
            scale = 512.0 / max_side
            h_out, w_out = int(h_out * scale), int(w_out * scale)
        elif max_side < 400:
            scale = 400.0 / max_side
            h_out, w_out = int(h_out * scale), int(w_out * scale)
        overlay = cv2.resize(overlay, (w_out, h_out), interpolation=cv2.INTER_CUBIC)

        encoded, buffer = cv2.imencode('.png', overlay)
        if not encoded:
            return ""
        img_base64 = base64.b64encode(buffer).decode('utf-8')
        return f"data:image/png;base64,{img_base64}"
