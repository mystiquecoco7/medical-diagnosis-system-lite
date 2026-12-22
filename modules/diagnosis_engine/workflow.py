# modules/diagnosis_engine/workflow.py
from typing import Dict, Any
from threading import Lock
import cv2
from utils.logger import medical_log
from modules.image_analysis.image_processor import MedicalImageProcessor, PREPROCESS_PROFILE
from utils.file_utils import get_file_hash
from modules.image_analysis.image_classifier import ChestPneumoniaClassifier
from modules.text_analysis.clinical_text_analyzer import ClinicalTextAnalyzer
from modules.image_analysis.yolo_detector import PneumoniaDetector

class MultimodalDiagnosisWorkflow:
    def __init__(self):
        self.image_processor = MedicalImageProcessor()
        self.image_classifier = ChestPneumoniaClassifier()
        self.text_analyzer = ClinicalTextAnalyzer()
        self.detector = PneumoniaDetector()
        self._model_lock = Lock()
        self.model_versions = {
            "preprocessing": PREPROCESS_PROFILE,
            "resnet18_sha256": get_file_hash(self.image_classifier.model_path, "sha256"),
            "yolo_sha256": get_file_hash(self.detector.model_path, "sha256"),
            "validation_status": "unverified",
            "yolo_detection_threshold": 0.3,
            "yolo_candidate_threshold": 0.15,
        }
        medical_log("本地影像与主诉分析已就绪", "info")

    def execute_workflow(self, image_path: str, patient_complaint: str) -> Dict[str, Any]:
        medical_log("================ 🏁 启动全链路多模态诊断 ================", "workflow")
        
        # 节点1：影像分析
        medical_log("【节点 1/3】执行胸片特征提取与推理...", "workflow")
        enhanced_img = self.image_processor.preprocess_chest_xray(image_path)
        medical_log("📊 开始 ResNet18 推理...", "info")
        # 权重复用。不让并行请求同时改写模型内部的推理状态。
        with self._model_lock:
            resnet_score = self.image_classifier.predict_pneumonia_score(enhanced_img)
            yolo_result = self.detector.detect_and_draw(image_path, conf=0.3)
            attention = self.image_classifier.get_heatmap_base64(enhanced_img, cv2.imread(image_path)) if resnet_score >= 50 else ""
        medical_log(f"📊 ResNet18 分数: {resnet_score}%", "info")
        medical_log(f"📊 YOLO检测判定结束。检测到 {yolo_result.get('count', 0)} 个肺炎置信病灶区域", "info")
        
        # 节点2：文本分析
        medical_log("【节点 2/3】执行临床文本规则初筛...", "workflow")
        rule_report = self.text_analyzer.analyze_symptoms(patient_complaint)
        
        return {
            "metadata": {"status": "success", "model_versions": self.model_versions},
            "image_ai_layer": {
                "resnet18_pneumonia_probability": f"{resnet_score}%",
                "heatmap_base64": yolo_result.get("annotated_image", ""),
                "attention_image": attention,
            },
            "rule_based_nlp_layer": rule_report,
            "yolo_layer": {
                "status": yolo_result["status"],
                "boxes_count": yolo_result.get("count", 0),
                "boxes": yolo_result.get("boxes", []),
                "annotated_image": yolo_result.get("annotated_image", ""),
                "candidate_boxes": yolo_result.get("candidate_boxes", []),
                "candidate_image": yolo_result.get("candidate_image", ""),
            }
        }
