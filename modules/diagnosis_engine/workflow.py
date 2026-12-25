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
from modules.diagnosis_engine.regional_fusion import load_fusion, predict_scores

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
            "yolo_model": self.detector.model_path.replace('\\', '/').rsplit('/', 1)[-1],
            "yolo_classes": self.detector.model.names if self.detector.is_ready else {},
            "validation_status": "unverified",
            "yolo_detection_threshold": 0.3,
            "yolo_candidate_threshold": 0.15,
        }
        self.fusion = load_fusion(self.model_versions, self.image_classifier.device)
        if self.fusion is not None:
            medical_log("九类区域图文融合权重已加载", "info")
        medical_log("本地影像与主诉分析已就绪", "info")

    def execute_workflow(self, image_path: str, patient_complaint: str, *, progress=None) -> Dict[str, Any]:
        medical_log("================ 🏁 启动全链路多模态诊断 ================", "workflow")
        
        # 节点1：影像分析
        medical_log("【节点 1/3】执行胸片特征提取与推理...", "workflow")
        resnet_score = None
        grid = None
        attention = ""
        # YOLO is the primary multi-category detector. The supplementary
        # classifier can be unavailable without discarding valid localization.
        with self._model_lock:
            if progress:
                progress("yolo")
            yolo_result = self.detector.detect_and_draw(image_path, conf=0.3)
            if progress:
                if yolo_result["status"] != "completed":
                    progress("yolo", "unavailable")
                progress("resnet")
            try:
                enhanced_img = self.image_processor.preprocess_chest_xray(image_path)
                resnet_score, grid = self.image_classifier.predict_with_grid(enhanced_img)
                if resnet_score >= 50:
                    original = cv2.imread(image_path, cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
                    attention = self.image_classifier.get_heatmap_base64(enhanced_img, original)
            except Exception as error:
                medical_log(f"ResNet18 补充分支暂不可用：{type(error).__name__}", "warning")
            if progress and resnet_score is None:
                progress("resnet", "unavailable")
        medical_log(f"YOLO 标出 {yolo_result.get('count', 0)} 个待复核区域；ResNet18 分数：{resnet_score}", "info")

        # 节点2：文本分析
        medical_log("【节点 2/3】执行临床文本规则初筛...", "workflow")
        if progress and patient_complaint:
            progress("text")
        rule_report = self.text_analyzer.analyze_symptoms(patient_complaint) if patient_complaint else {}
        fusion = {"status": "unavailable", "reason": "encoder_unavailable" if grid is None else "weights_unavailable"}
        if grid is not None and self.fusion is not None:
            if progress:
                progress("fusion")
            try:
                width, height = yolo_result.get("image_size", (1, 1))
                fusion = predict_scores(self.fusion, grid, yolo_result.get("boxes", []), width, height,
                                        patient_complaint, progress=progress)
            except (RuntimeError, ValueError):
                fusion = {"status": "unavailable", "reason": "inference_failed"}
                medical_log("区域融合推理失败，保留独立影像和主诉证据", "warning")
        if progress and fusion["status"] != "completed":
            progress("fusion", "unavailable")
            progress("score", "unavailable")
        
        return {
            "metadata": {"status": "success", "model_versions": self.model_versions},
            "image_ai_layer": {
                "resnet18_pneumonia_probability": f"{resnet_score}%" if resnet_score is not None else None,
                "heatmap_base64": yolo_result.get("annotated_image", ""),
                "attention_image": attention,
            },
            "rule_based_nlp_layer": rule_report,
            "regional_fusion": fusion,
            "yolo_layer": {
                "status": yolo_result["status"],
                "boxes_count": yolo_result.get("count", 0),
                "boxes": yolo_result.get("boxes", []),
                "annotated_image": yolo_result.get("annotated_image", ""),
                "candidate_boxes": yolo_result.get("candidate_boxes", []),
                "candidate_image": yolo_result.get("candidate_image", ""),
            }
        }
