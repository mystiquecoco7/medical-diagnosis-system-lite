"""Class-level alignment of independent image and clinical text evidence."""
from collections import defaultdict
from modules.image_analysis.yolo_detector import FINDING_LABELS
from modules.text_analysis.clinical_text_analyzer import STATUS_LABELS


# History topics to check alongside each finding. These are not disease weights.
# Merck Manual: Evaluation of the Patient With Pulmonary Issues
# https://www.merckmanuals.com/professional/pulmonary-disorders/approach-to-the-pulmonary-patient/evaluation-of-the-patient-with-pulmonary-issues
FINDING_CONTEXT = {
    "Atelectasis": ("dyspnea", "cough"),
    "Calcification": ("course",),
    "Consolidation": ("fever", "cough", "sputum", "dyspnea", "chills"),
    "Effusion": ("dyspnea", "chest_pain", "cough"),
    "Emphysema": ("dyspnea", "cough", "wheeze", "smoking"),
    "Fibrosis": ("dyspnea", "cough", "course"),
    "Fracture": ("trauma", "chest_pain", "location"),
    "Mass": ("cough", "hemoptysis", "weight_loss", "smoking"),
    "Nodule": ("course", "smoking"),
    "Pneumothorax": ("dyspnea", "chest_pain", "onset", "trauma"),
    "pneumonia": ("fever", "cough", "sputum", "dyspnea", "chills"),
}
CANONICAL = {key.casefold(): key for key in FINDING_LABELS}

# Explicit symptom combinations are clinical questions for review. Their
# presence does not establish an etiology or a calibrated likelihood.
TEXT_PATTERNS = [
    ("发热或寒战伴呼吸道症状", ("fever", "chills"), ("cough", "sputum", "dyspnea"),
     "核对感染相关病程、体温记录、痰液变化及胸片异常。"),
    ("急性胸部症状", ("onset",), ("chest_pain", "dyspnea"),
     "核对起病时间、疼痛部位、呼吸状态及原片所见。"),
    ("外伤相关胸部症状", ("trauma",), ("chest_pain", "dyspnea"),
     "核对受伤时间、部位、胸壁症状和影像定位。"),
    ("呼吸道症状与病程或暴露线索", ("course", "smoking"), ("cough", "dyspnea", "wheeze"),
     "核对病程、既往呼吸系统病史、吸烟史及既往影像。"),
    ("呼吸道症状伴全身线索", ("weight_loss", "night_sweats"), ("cough", "hemoptysis", "dyspnea"),
     "核对症状持续时间、体重及全身情况，并对照既往检查。"),
]


def clinical_text_patterns(evidence):
    cards = [card for card in evidence if card.get("status") == "mentioned"]
    patterns = []
    for title, first, second, note in TEXT_PATTERNS:
        if not any(card.get("category") in first for card in cards):
            continue
        if not any(card.get("category") in second for card in cards):
            continue
        matched = [card for card in cards if card.get("category") in first + second]
        terms = list(dict.fromkeys(card["title"] for card in matched))
        refs = [card["id"] for card in matched]
        patterns.append({
            "id": f"P{len(patterns) + 1}", "kind": "text", "title": title,
            "value": "、".join(terms), "detail": note + " 对照 " + "、".join(refs),
            "evidence_ids": refs,
        })
    return patterns


def class_name(box):
    name = box.get("class_name") or box.get("class_label") or "未分类"
    return CANONICAL.get(str(name).casefold(), str(name))


def representative_regions(boxes, limit):
    """Retain a reference from every detected class before filling the budget."""
    if len(boxes) <= limit:
        return boxes
    ranked = sorted(boxes, key=lambda box: -box["confidence"])
    by_class = {}
    for box in ranked:
        by_class.setdefault(class_name(box), box)
    selected = list(by_class.values())
    chosen = {id(box) for box in selected}
    for box in ranked:
        if len(selected) >= limit:
            break
        if id(box) not in chosen:
            selected.append(box)
    return selected


def align_evidence(evidence, boxes, candidates, image_status, yolo_status, model_classes, resnet_score):
    """Keep detection counts and scores separate from text and clinical context."""
    groups = defaultdict(lambda: {"regular": [], "candidate": [], "text": [], "refs": []})
    for tier, regions in (("regular", boxes), ("candidate", candidates)):
        for region in regions:
            groups[class_name(region)][tier].append(region)
    for card in evidence:
        region = card.get("region")
        if region:
            groups[class_name(region)]["refs"].append(card["id"])
        elif card.get("mention_type") == "finding":
            groups[card["category"]]["text"].append(card)
    names = model_classes.values() if isinstance(model_classes, dict) else (model_classes or [])
    supported = {CANONICAL.get(str(name).casefold(), str(name)) for name in names}
    rows = []
    for name, group in groups.items():
        regular, candidate, text = group["regular"], group["candidate"], group["text"]
        visual = regular + candidate
        label = FINDING_LABELS.get(name) or (visual[0].get("class_label") if visual else name) or name
        positive = any(card.get("status") == "mentioned" for card in text)
        negative = any(card.get("status") == "negated" for card in text)
        context = [
            card for card in evidence
            if card.get("mention_type") in ("symptom", "context")
            and card.get("category") in FINDING_CONTEXT.get(name, ())
            and card.get("status") == "mentioned"
        ]
        other_context = [
            card for card in evidence
            if card.get("mention_type") in ("symptom", "context")
            and card.get("category") in FINDING_CONTEXT.get(name, ())
            and card.get("status") in ("negated", "historical", "uncertain")
        ]
        refs = group["refs"] + [card["id"] for card in text + context + other_context]
        if regular and positive and negative:
            relation = "影像提示，主诉有提及及否认表述"
        elif regular and positive:
            relation = "影像与主诉均提示同类异常"
        elif regular and negative:
            relation = "影像提示，主诉有否认表述"
        elif regular and text:
            relation = "影像提示，主诉为既往或待确认线索"
        elif regular and context:
            relation = "影像提示，主诉含相关复核线索"
        elif regular:
            relation = "影像提示，主诉未明确提及该类别"
        elif candidate:
            relation = "低置信定位候选，需核对原片"
        elif name == "pneumonia" and resnet_score is not None:
            relation = "主诉提及肺炎，另有整图分类分数可参考"
            refs.append("I1")
        elif image_status == "not_provided":
            relation = "仅文本线索（未上传胸片）"
        elif yolo_status != "completed":
            relation = "仅文本线索（定位结果不可用）"
        elif supported and name not in supported:
            relation = "仅文本线索（定位模型未覆盖该类别）"
        else:
            relation = "仅文本线索，暂无对应定位"
        rows.append({
            "class_name": name, "label": label,
            "regular_count": len(regular), "candidate_count": len(candidate),
            "max_confidence": round(max(box["confidence"] for box in regular), 4) if regular else None,
            "candidate_max_confidence": round(max(box["confidence"] for box in candidate), 4) if candidate else None,
            "relation": relation,
            "text_status": "、".join(dict.fromkeys(STATUS_LABELS.get(card.get("status"), "待核对") for card in text)) or "未明确提及",
            "context_terms": list(dict.fromkeys(card["title"] for card in context)),
            "qualified_context": list(dict.fromkeys(
                f"{card['title']}（{STATUS_LABELS[card['status']]}）" for card in other_context
            )),
            "evidence_ids": list(dict.fromkeys(refs)),
        })
    rows.sort(key=lambda row: (not row["regular_count"], not row["candidate_count"], -(row["max_confidence"] or 0), row["label"]))
    return rows


def visual_summary(rows, yolo_status, image_status):
    if image_status == "not_provided":
        return "未上传胸片，未进行影像分析"
    if yolo_status != "completed":
        return "定位模型未提供结果"
    regular = [f"{row['label']} {row['regular_count']}处" for row in rows if row["regular_count"]]
    candidate = [f"{row['label']} {row['candidate_count']}处" for row in rows if row["candidate_count"]]
    summary = "正式定位提示：" + "、".join(regular) if regular else "定位模型未标出可疑区域"
    if candidate:
        summary += "；低置信候选：" + "、".join(candidate)
    return summary


def fusion_cards(rows):
    cards = []
    for index, row in enumerate(rows, start=1):
        details = [
            f"正式定位 {row['regular_count']}处，低置信候选 {row['candidate_count']}处",
            f"主诉同类描述：{row['text_status']}",
        ]
        if row["context_terms"]:
            details.append("相关复核线索：" + "、".join(row["context_terms"]))
        if row["qualified_context"]:
            details.append("其他临床表述：" + "、".join(row["qualified_context"]))
        details.append("依据：" + "、".join(row["evidence_ids"]))
        cards.append({
            "id": f"F{index}", "kind": "fusion", "title": row["label"] + " · 图文对照",
            "value": row["relation"], "detail": "；".join(details),
            "evidence_ids": row["evidence_ids"],
        })
    return cards
