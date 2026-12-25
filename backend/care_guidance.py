"""Locally curated, clinician-facing guideline reference cards."""

import re


CAP_NAMES = {"成人社区获得性肺炎", "社区获得性肺炎", "community-acquired pneumonia"}
UNCERTAIN = re.compile(r"待排|待查|待定|待确认|待明确|疑似|可疑|可能|考虑|排除|除外|否认|未见|不支持|\bsuspected\b|\bpossible\b|\bunlikely\b|\bno\b", re.I)

CAP_REFERENCES = (
    {
        "id": "nice-ng250-cap-place",
        "title": "评估严重程度与诊疗场所",
        "section": "1.2.1、1.2.7",
        "url": "https://www.nice.org.uk/guidance/qs110/chapter/Quality-statement-1-Mortality-risk-assessment",
        "draft": "结合临床评估及适用于当前诊疗场所的严重程度评估结果，确定后续诊疗场所和监测计划。",
    },
    {
        "id": "nice-ng250-cap-options",
        "title": "核对治疗方案的适用条件",
        "section": "1.6.1",
        "url": "https://www.nice.org.uk/guidance/NG250/chapter/recommendations#antibiotic-treatment-for-community-acquired-pneumonia",
        "draft": "由医师结合病情严重程度、并发症风险、过敏史及本地抗菌药物管理规范，确定适合本次就诊的治疗方案。",
    },
    {
        "id": "nice-ng250-cap-followup",
        "title": "说明复评安排与再次求医时机",
        "section": "1.10.1–1.10.4",
        "url": "https://www.nice.org.uk/guidance/qs110/chapter/Quality-statement-4-Information-about-community-acquired-pneumonia",
        "draft": "按医师约定复评，了解预计恢复过程。如症状明显加重或恢复情况与医师说明不符，请及时联系医疗机构。",
    },
)


def guideline_options(conclusion, patient_age):
    diagnosis = re.split(r"[，,；;。.（(\n]", conclusion, maxsplit=1)[0].strip().lower()
    if diagnosis not in CAP_NAMES or UNCERTAIN.search(conclusion):
        return {"sources": [], "message": "未匹配到适用指南。目前支持已确认的成人社区获得性肺炎，可继续手动填写医师建议。"}
    age = re.fullmatch(r"([0-9]{1,3})(?:\s*(?:周)?岁)?", str(patient_age or "").strip())
    if not age or not 18 <= int(age[1]) <= 150:
        return {"sources": [], "message": "本条指南参考仅供已确认的成年病例。请核对报告年龄，可继续手动填写建议。"}
    return {
        "message": "适用于成人社区获得性肺炎。采纳前请结合本院规范与患者资料核对。",
        "sources": [{**card, "source": "NICE NG250", "version": "2025"} for card in CAP_REFERENCES],
    }
