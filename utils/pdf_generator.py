import base64
import re
from binascii import Error as Base64Error
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, UnidentifiedImageError
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image as PDFImage
from reportlab.platypus import CondPageBreak, KeepTogether, Paragraph, SimpleDocTemplate
from utils.image_reader import open_supported_image


FONT_NAME = "ScreeningReportChinese"
FONT_PATH = Path(__file__).resolve().parents[1] / "frontend/public/fonts/hpsimplifiedhans-regular.ttf"
pdfmetrics.registerFont(TTFont(FONT_NAME, str(FONT_PATH)))

BODY = ParagraphStyle(
    "Body", fontName=FONT_NAME, fontSize=10, leading=16,
    textColor=colors.HexColor("#173541"), wordWrap="CJK", spaceAfter=6,
)
TITLE = ParagraphStyle("Title", parent=BODY, fontSize=23, leading=30, spaceAfter=8, keepWithNext=True)
SECTION = ParagraphStyle(
    "Section", parent=BODY, fontSize=13, leading=19, spaceBefore=12, spaceAfter=6,
    textColor=colors.HexColor("#126775"),
)
NOTE = ParagraphStyle("Note", parent=BODY, fontSize=9, leading=14, textColor=colors.HexColor("#4e636b"))
PATIENT_BODY = ParagraphStyle("PatientBody", parent=BODY, fontSize=13, leading=22, spaceAfter=9)
PATIENT_SECTION = ParagraphStyle("PatientSection", parent=SECTION, fontSize=16, leading=24, keepWithNext=True)


def paragraph(value, style=BODY):
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
    return Paragraph(escape(clean).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br/>"), style)


def report_image(data_url, available_width):
    if not data_url.startswith("data:image/"):
        return None
    try:
        image_bytes = base64.b64decode(data_url.split(",", 1)[1], validate=True)
        with open_supported_image(image_bytes) as image:
            width, height = image.size
            image.verify()
    except (Base64Error, IndexError, UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return None
    scale = min(available_width / width, 220 / height)
    return PDFImage(BytesIO(image_bytes), width=width * scale, height=height * scale, hAlign="LEFT")


def draw_footer(canvas, document):
    canvas.saveState()
    width, _ = document.pagesize
    canvas.setStrokeColor(colors.HexColor("#d8e4e8"))
    canvas.line(document.leftMargin, 43, width - document.rightMargin, 43)
    canvas.setFont(FONT_NAME, 9)
    canvas.setFillColor(NOTE.textColor)
    canvas.drawString(document.leftMargin, 28, "医师复核报告" if getattr(document, "mmads_published", False) else "AI 辅助筛查记录 · 需人工复核")
    canvas.drawRightString(width - document.rightMargin, 28, f"第 {document.page} 页")
    canvas.restoreState()


def build_screening_pdf(snapshot, patient_only=False):
    report = snapshot["report_data"]
    record = snapshot["linked_record"]
    buffer = BytesIO()
    document = SimpleDocTemplate(
        buffer, pagesize=A4, title="多模态辅助筛查报告", author="MMADS",
        leftMargin=45, rightMargin=45, topMargin=42, bottomMargin=55,
    )
    publication = snapshot.get("publication")
    document.mmads_published = bool(publication)
    story = []

    def add(value, style=BODY):
        if style is SECTION or style is PATIENT_SECTION:
            story.append(CondPageBreak(66))
        if patient_only:
            style = PATIENT_BODY if style is BODY else PATIENT_SECTION if style is SECTION else style
        story.append(paragraph(value, style))

    add("患者检查与诊疗说明" if patient_only else "医师复核报告" if publication else "多模态辅助筛查报告（草稿）", TITLE)
    add(f"报告编号 {report['report_id']}\n生成时间 {report['created_at'] or '未记录'}", NOTE)
    if publication:
        add(f"正式版本：第 {publication['version']} 版 · 发布时间：{publication['published_at']}", NOTE)
    else:
        add("AI 辅助生成，仅供筛查与人工复核使用。", NOTE)

    add("患者与病历", SECTION)
    age = report["patient_age"]
    age_text = f"{age} 岁" if age.isdecimal() else age or "待填写"
    add(f"患者姓名：{report['patient_name'] or '待填写'}    性别：{report['patient_sex'] or '待填写'}    年龄：{age_text}")
    add(f"报告医生：{report['doctor_name'] or '未记录'}")
    if record:
        add(f"已关联病历：{record['medrec_id']}\n关联时间：{record['created_at']}")
    elif publication and not publication["patient_id"]:
        add("临时就诊报告")
    else:
        add("病历状态：待关联" if snapshot["can_associate"] else "病历状态：存档")

    if publication:
        add("医师确认结论", SECTION)
        add(publication["conclusion"])
        explanation = publication.get("patient_explanation", {})
        if explanation.get("summary"):
            add("本次检查说明", SECTION)
            add(explanation["summary"])
        if explanation.get("directions"):
            add("可能的诊断方向与待确认事项", SECTION)
            add(explanation["directions"])
        add("接下来怎么办" if patient_only else "医师建议", SECTION)
        add(publication["advice"] or "未填写")
        if publication.get("guideline_sources"):
            add("指南依据", SECTION)
            for source in publication["guideline_sources"]:
                add(f"{source['source']}（{source['version']}） · {source['section']} · {source['title']}")
                add(source["url"], NOTE)
    if patient_only:
        document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
        return buffer.getvalue()

    add("主诉与文本证据", SECTION)
    add(report["symptoms_text"] or "未录入主诉")
    if report.get("patient_history"):
        add("患者健康史（档案或医师补充）", NOTE)
        add(report["patient_history"])
    if report.get("text_summary"):
        add(report["text_summary"])
    for card in (card for card in snapshot["evidence"] if card["kind"] == "text"):
        add(f"{card['id']} · {card['title']}：{card['value']}", NOTE)
    if not snapshot["evidence"] and report["extracted_symptoms"]:
        add(f"提取症状：{report['extracted_symptoms']}")

    add("影像筛查", SECTION)
    add(f"影像类型：{report['image_type'] or '未记录'}")
    info = report.get("image_info")
    if info:
        add(f"读取文件：{info['format']} · {info['width']} × {info['height']} · SHA256 {info['sha256']}", NOTE)
    model_versions = report.get("model_versions") or {}
    if model_versions:
        add(f"预处理：{model_versions.get('preprocessing', '未记录')} · 模型性能状态：未验证", NOTE)
        add(f"ResNet18 SHA256 {model_versions.get('resnet18_sha256', '')}", NOTE)
        add(f"YOLO SHA256 {model_versions.get('yolo_sha256', '')}", NOTE)
    add(f"I1 · ResNet18 肺炎分类参考分数：{report['resnet_score'] or '未分析'}")
    add(f"I2 · 定位结果：{report['lesion_location'] or '未记录'}")
    for card in snapshot["evidence"]:
        if card.get("region"):
            add(f"{card['id']} · {card['title']}：{card['value']} · {card['detail']}", NOTE)
    add(report["image_findings"] or "未记录影像表现")
    if snapshot["evidence_warning"]:
        add(snapshot["evidence_warning"], NOTE)
    original = report_image(report.get("image_preview", ""), document.width)
    if original:
        story.append(KeepTogether([original, paragraph("图 · 本次上传影像的本地预览", NOTE)]))
    image = report_image(report["heatmap_image"], document.width)
    if image:
        story.append(KeepTogether([image, paragraph("图 · YOLO 待复核区域", NOTE)]))
    for key, caption in (("candidate_image", "图 · YOLO 低置信候选区域（需人工确认）"),
                         ("attention_image", "图 · ResNet18 Grad-CAM 分类关注区域（非病灶定位）")):
        preview = report_image(report.get(key, ""), document.width)
        if preview:
            story.append(KeepTogether([preview, paragraph(caption, NOTE)]))

    if report.get("alignment"):
        add("逐类图文证据对照", SECTION)
        for row in report["alignment"]:
            score = row.get("max_confidence")
            score_text = f"，最高定位置信分数 {score:.1%}" if score is not None else ""
            add(f"{row['label']} · {row['relation']}", NOTE)
            add(f"正式定位 {row['regular_count']} 处{score_text}；低置信候选 {row['candidate_count']} 处；主诉同类表述：{row['text_status']}")
            if row.get("context_terms"):
                add("相关复核线索：" + "、".join(row["context_terms"]))
            if row.get("qualified_context"):
                add("其他临床表述：" + "、".join(row["qualified_context"]))
            add("依据：" + "、".join(row["evidence_ids"]), NOTE)

    add("本地报告摘要", SECTION)
    add(report["final_diagnosis"] or "待人工复核")
    if report["initial_diagnosis"]:
        add(f"影像待复核类别：{report['initial_diagnosis']}")
    add(f"风险等级记录：{report['severity_display']}")
    if report["reasoning"]:
        add(report["reasoning"])
    for item in report["advice_list"]:
        add(f"· {item}")

    add("云端辅助复核", SECTION)
    for mode, label in (("quick", "快速摘要"), ("deep", "三角色会诊")):
        review = snapshot["reviews"].get(mode)
        if review:
            for role in review["results"]:
                if role["status"] == "completed":
                    add(f"{label} · {role['role']}", NOTE)
                    if role.get("paragraphs"):
                        for section in role["paragraphs"]:
                            add(f"{section['title']}（证据 {'、'.join(section['evidence_ids'])}）", NOTE)
                            add(section["text"])
                    else:
                        add(role["summary"])
                        add(f"证据 {'、'.join(role['evidence_ids'])}", NOTE)
                    add(f"核对事项：{role['limitation']}", NOTE)
    if not snapshot["reviews"]:
        add("未保存云端复核结果。", NOTE)

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    return buffer.getvalue()
