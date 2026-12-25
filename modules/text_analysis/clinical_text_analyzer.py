"""Extract structured Chinese/English clinical evidence with source offsets."""
import re
from utils.logger import medical_log


SYMPTOMS = {
    "fever": ("发热", "发烧", "高热", "低烧", "体温高", "fever", "febrile"),
    "cough": ("咳嗽", "干咳", "cough", "dry cough", "productive cough"),
    "sputum": ("咳痰", "黄痰", "脓痰", "浓痰", "白痰", "痰多", "sputum", "phlegm"),
    "dyspnea": ("呼吸困难", "气促", "气短", "胸闷", "喘不上气", "呼吸很费劲", "呼吸急促", "shortness of breath", "dyspnea", "breathlessness"),
    "chest_pain": ("胸痛", "肋骨痛", "胸口痛", "胸口疼", "胸口有点疼", "胸壁痛", "胸部疼痛", "chest pain", "rib pain", "pleuritic pain"),
    "hemoptysis": ("咯血", "咳血", "痰中带血", "hemoptysis", "haemoptysis"),
    "wheeze": ("喘息", "哮鸣", "喘鸣", "wheezing", "wheeze"),
    "fatigue": ("乏力", "疲劳", "fatigue", "weakness"),
    "chills": ("寒战", "畏寒", "chills"),
    "weight_loss": ("体重下降", "消瘦", "体重减轻", "weight loss"),
    "night_sweats": ("盗汗", "night sweats"),
    "trauma": ("胸部外伤", "外伤", "胸部撞击", "撞击", "摔伤", "跌倒", "车祸", "trauma", "injury", "fall"),
    "smoking": ("吸烟", "抽烟", "smoking", "smoker"),
    "onset": ("突发", "突然", "急性起病", "sudden onset", "suddenly", "sudden"),
    "course": ("逐渐加重", "持续加重", "进行性加重", "反复", "缓解", "worsening", "progressive", "recurrent", "improving"),
    "location": ("左侧", "右侧", "双侧", "左胸", "右胸", "left-sided", "right-sided", "bilateral"),
}
FINDINGS = {
    "Atelectasis": ("肺不张", "atelectasis"),
    "Calcification": ("钙化", "calcification", "calcified"),
    "Consolidation": ("肺实变", "实变", "consolidation"),
    "Effusion": ("胸腔积液", "胸水", "胸膜积液", "pleural effusion", "effusion"),
    "Emphysema": ("肺气肿", "emphysema"),
    "Fibrosis": ("肺纤维化", "纤维化", "fibrosis"),
    "Fracture": ("肋骨骨折", "骨折", "rib fracture", "fracture"),
    "Mass": ("肺部肿块", "肿块", "lung mass", "mass"),
    "Nodule": ("肺结节", "结节", "pulmonary nodule", "lung nodule", "nodule"),
    "Pneumothorax": ("气胸", "pneumothorax"),
    "pneumonia": ("肺炎", "pneumonia"),
}
CONTEXT_CATEGORIES = {"trauma", "smoking", "onset", "course", "location"}
STATUS_LABELS = {
    "mentioned": "主诉中提到", "negated": "疑似否认",
    "uncertain": "主诉中待确认", "historical": "既往或背景线索",
}
BOUNDARY = re.compile(
    r"[。；;!?！？\n]|(?<!\d)\.|\.(?!\d)|但是|然而|但|同时出现|(?<!不)(?<!未)(?<!无)伴有|(?<!未)(?<!不)出现"
    r"|[，,](?=\s*(?:有|患者|目前|现|已|出现|诉|血氧|体温|心率|脉搏|呼吸频率|SpO2|SpO₂|temperature|heart rate|respiratory rate))|\b(?:but|however|reports?|has|developed|with)\b", re.I
)
NEGATION = re.compile(r"未见|未出现|未诉|否认|没有|无明显|不伴有|不伴|无|没|\b(?:no|not|denies|denied|without|negative for)\b", re.I)
UNCERTAIN = re.compile(r"不能排除|不排除|尚不确定|疑似|怀疑|考虑|可能|待排|\b(?:possible|suspected|cannot exclude|rule out|may have)\b", re.I)
HISTORY = re.compile(r"既往|曾患|曾有|病史|家族史|\b(?:history of|previous|prior|family history of)\b", re.I)


def mention_status(text, start, end):
    prefix = text[:start]
    boundaries = [match for match in BOUNDARY.finditer(text) if match.end() <= start]
    clause = prefix[boundaries[-1].end():] if boundaries else prefix
    markers = [
        (match.start(), match.end(), status)
        for pattern, status in ((NEGATION, "negated"), (UNCERTAIN, "uncertain"), (HISTORY, "historical"))
        for match in pattern.finditer(clause)
    ]
    if markers:
        _, finish, status = max(markers, key=lambda item: (item[1], item[1]-item[0]))
        if not re.search(r"伴随|表现为|自述|主诉|\b(?:experiences?|complains of)\b", clause[finish:], re.I):
            return status
    if re.search(r"不\s*$", clause):
        return "negated"
    if re.match(r"\s*(?:待排|可能[？?]|\?)", text[end:]):
        return "uncertain"
    if re.match(r"\s*(?:病史|史\b)", text[end:]):
        return "historical"
    return "mentioned"


def extract_mentions(text):
    candidates = []
    for kind, vocabulary in (("symptom", SYMPTOMS), ("finding", FINDINGS)):
        for category, terms in vocabulary.items():
            mention_type = "context" if category in CONTEXT_CATEGORIES else kind
            for term in terms:
                pattern = r"\b" + re.escape(term) + r"s?\b" if term.isascii() else re.escape(term)
                for match in re.finditer(pattern, text, re.I):
                    candidates.append({
                        "term": match.group(), "category": category, "type": mention_type,
                        "start": match.start(), "end": match.end(),
                        "status": mention_status(text, match.start(), match.end()),
                    })
    mentions = []
    for item in sorted(candidates, key=lambda row: (row["start"], -(row["end"] - row["start"]))):
        if mentions and item["start"] < mentions[-1]["end"]:
            continue
        mentions.append(item)
    return mentions


def extract_measurements(text):
    patterns = [
        ("temperature", "体温", r"(?:体温\s*[:：]?\s*|temperature\s*[:：]?\s*)?(\d{2}(?:\.\d+)?)\s*(?:℃|度|°\s*C|C\b)", "℃"),
        ("oxygen", "血氧饱和度", r"(?:SpO2|SpO₂|血氧饱和度|血氧)\s*[:：=]?\s*(\d{2,3}(?:\.\d+)?)\s*%?", "%"),
        ("respiration", "呼吸频率", r"(?:呼吸频率|呼吸\s*频次|respiratory rate|RR)\s*[:：=]?\s*(\d{1,3})(?:\s*(?:次/分|/min|bpm))?", "次/分"),
        ("pulse", "心率", r"(?:心率|脉搏|heart rate|HR)\s*[:：=]?\s*(\d{1,3})(?:\s*(?:次/分|/min|bpm))?", "次/分"),
        ("duration", "持续时间", r"((?:\d+(?:\.\d+)?|[一二三四五六七八九十两半]+)\s*(?:小时|天|周|个月|月|年|hours?\b|days?\b|weeks?\b|months?\b|years?\b))", ""),
    ]
    measurements = []
    for key, label, pattern, unit in patterns:
        for match in re.finditer(pattern, text, re.I):
            measurements.append({
                "key": key, "label": label, "value": match.group(1) + unit,
                "start": match.start(), "end": match.end(),
                "status": mention_status(text, match.start(), match.end()),
            })
    return sorted(measurements, key=lambda row: row["start"])


class ClinicalTextAnalyzer:
    def analyze_symptoms(self, text):
        medical_log("提取主诉症状、异常名称和临床上下文", "info")
        mentions = extract_mentions(text or "")
        measurements = extract_measurements(text or "")
        symptoms = list(dict.fromkeys(
            item["term"] for item in mentions
            if item["type"] == "symptom" and item["status"] == "mentioned"
        ))
        return {
            "success": bool(text),
            "extracted_vitals": {
                "detected_symptoms": symptoms,
                "symptom_mentions": mentions,
                "measurements": measurements,
                "body_temperature": next((m["value"] for m in measurements if m["key"] == "temperature" and m["status"] == "mentioned"), "未提及"),
                "duration": next((m["value"] for m in measurements if m["key"] == "duration" and m["status"] == "mentioned"), "未知"),
            },
            "disease_matching_scores": {},
            "preliminary_assessment": {
                "suggested_disease": "", "risk_level": "UNKNOWN",
                "advice": "核对主诉原文、现病史及测量记录。"
            },
        }
