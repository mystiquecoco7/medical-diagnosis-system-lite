"""Run the optional local MedGemma review without a network service."""
import os
from pathlib import Path
import re
import subprocess
from threading import BoundedSemaphore

from PIL import Image
from modules.text_analysis.clinical_text_analyzer import FINDINGS, mention_status


ROOT = Path(__file__).resolve().parents[2]
MODEL = "medgemma-1.5-4b-it"
REVIEW_SLOT = BoundedSemaphore(1)
PROMPT = (
    "Describe only the visible findings of this chest radiograph in English. Begin with FINDINGS:. "
    "Use short sentences and include side and location when identifiable. Express uncertainty. "
    "Do not repeat image text, dates, names or identifiers. Do not give a diagnosis or treatment."
)
EVIDENCE_ID = "MG1"
IMAGE_HEADING = re.compile(r"^[ \t#*]*(?:image (?:observations|findings)|(?:radiograph(?:ic)? )?findings)\b[* \t]*:?[* \t]*", re.I | re.M)
OTHER_HEADING = re.compile(r"\b(?:impression|diagnosis|conclusion|chief complaint|patient chief complaint|"
                           r"complaint(?: to correlate)?|limitations?)[* \t]*:", re.I)
EXTRA_TERMS = {
    "肺部阴影": ("opacity", "opacities", "opacification"),
    "间质纹理改变": ("interstitial markings", "interstitial opacities"),
    "肺过度充气": ("hyperinflation", "hyperinflated"),
    "心影增大": ("cardiomegaly", "enlarged cardiac silhouette", "enlarged heart"),
    "肺水肿": ("pulmonary edema", "pulmonary oedema"),
    "气管插管": ("endotracheal tube", "tracheostomy tube"),
    "中心静脉导管": ("central venous catheter", "central venous line", "central line"),
    "胃管": ("enteric tube", "nasogastric tube", "feeding tube", "orogastric tube"),
    "急性心肺异常": ("acute cardiopulmonary abnormality", "acute cardiopulmonary disease"),
}
IMAGING_TERMS = [(label, re.compile(r"\b(?:" + "|".join(map(re.escape, terms)) + r")s?\b", re.I))
                 for label, terms in ({**{terms[0]: terms[1:] for terms in FINDINGS.values()}, **EXTRA_TERMS}).items()]
AFTER_NEGATION = re.compile(r"\s+(?:is |are |was |were )?(?:not (?:seen|identified|visualized|present)|absent)\b", re.I)
UNCERTAIN_PREFIX = re.compile(r"\b(?:possibly|may represent|suggestive of|concerning for|questionable)\b", re.I)
SIDE_LABELS = {"left": "左侧", "right": "右侧", "bilateral": "双侧", "bilaterally": "双侧"}


def medgemma_evidence(review):
    """Project the image description to fixed labels before any cloud request."""
    if not review or review.get("status") != "completed" or not isinstance(review.get("text"), str):
        return None
    text = review["text"][:4000]
    heading = IMAGE_HEADING.search(text)
    if heading:
        text = text[heading.end():]
    elif review.get("input") != "image_only":
        return None
    stop = OTHER_HEADING.search(text)
    if stop:
        text = text[:stop.start()]

    descriptions = []
    for clause in re.split(r"[.;\n]+|\b(?:but|however)\b", text, flags=re.I):
        sides = set(re.findall(r"\b(?:left|right|bilateral(?:ly)?)\b", clause.lower()))
        side = SIDE_LABELS[next(iter(sides))] if len(sides) == 1 else ""
        for label, pattern in IMAGING_TERMS:
            for match in pattern.finditer(clause):
                state = mention_status(clause, match.start(), match.end())
                if AFTER_NEGATION.match(clause[match.end():]):
                    state = "negated"
                if state == "mentioned" and UNCERTAIN_PREFIX.search(clause[:match.start()]):
                    state = "uncertain"
                if state == "historical":
                    continue
                qualifier = {"mentioned": "提示", "negated": "描述未见", "uncertain": "不确定"}[state]
                descriptions.append(f"{side}{label}（{qualifier}）")
    if not descriptions:
        return None
    return {
        "id": EVIDENCE_ID, "kind": "image", "title": "MedGemma · 本地影像描述",
        "value": "；".join(list(dict.fromkeys(descriptions))[:16]),
        "detail": "从本地 MedGemma 读片草稿提取的标准影像线索。部位和确定性按本地描述记录，需结合原片及 YOLO 证据复核。",
    }


def review_locally(image_path):
    if not REVIEW_SLOT.acquire(blocking=False):
        return {"status": "busy", "model_id": MODEL}
    try:
        bundle = Path(os.getenv("MMADS_MEDGEMMA_DIR") or ROOT / "test").resolve()
        runtime = "llama-mtmd-cli.exe" if os.name == "nt" else "llama-mtmd-cli"
        executable = bundle / "bin" / "llama" / runtime
        model = bundle / "models" / "medgemma-1.5-4b-it-UD-Q4_K_XL.gguf"
        projector = bundle / "models" / "mmproj15-F16.gguf"
        if not all(path.is_file() for path in (executable, model, projector)):
            return {"status": "unavailable", "model_id": MODEL}

        source = Path(image_path).resolve()
        review_image = source.with_name("local-review.png")
        prompt_path = source.with_name("local-review.txt")
        with Image.open(source) as image:
            image = image.convert("RGB")
            image.thumbnail((1024, 1024))
            image.save(review_image)
        prompt_path.write_text(PROMPT, encoding="utf-8")
        args = [str(executable), "-m", str(model), "--mmproj", str(projector), "--image", str(review_image),
                "-f", str(prompt_path), "-t", "6", "-n", "180", "-c", "3072", "--temp", "0", "-ngl", "0",
                "--offline", "--no-warmup", "--no-mmproj-offload"]
        result = subprocess.run(args, cwd=executable.parent, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                timeout=115, encoding="utf-8", errors="replace",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        review = result.stdout.strip()[:4000]
        if result.returncode != 0 or not review:
            return {"status": "failed", "model_id": MODEL}
        return {"status": "completed", "model_id": MODEL, "input": "image_only", "text": review}
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "model_id": MODEL}
    except (OSError, ValueError):
        return {"status": "failed", "model_id": MODEL}
    finally:
        REVIEW_SLOT.release()
