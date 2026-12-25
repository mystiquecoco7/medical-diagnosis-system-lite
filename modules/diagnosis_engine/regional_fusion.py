"""Nine-label ROI and complaint fusion, shared by training and screening."""
import logging
import os
from pathlib import Path

import torch
from torch import nn
from torchvision.ops import roi_align

from modules.text_analysis.clinical_text_analyzer import (
    STATUS_LABELS, SYMPTOMS, extract_measurements, extract_mentions,
)


LABELS = {
    "Cardiomegaly": "心影增大", "PleuralEffusion": "胸腔积液", "Consolidation": "肺实变",
    "Atelectasis": "肺不张", "Pneumothorax": "气胸", "PulmonaryEdema": "肺水肿",
    "Fracture": "骨折", "NoduleMass": "结节或肿块", "Emphysema": "肺气肿",
}
MAX_REGIONS = 8
MAX_TERMS = 24
VOCAB = {
    (category, status): 2 + index * len(STATUS_LABELS) + offset
    for index, category in enumerate((*SYMPTOMS, "temperature", "oxygen", "respiration", "pulse", "duration"))
    for offset, status in enumerate(STATUS_LABELS)
}
MODEL_ID = "mmads-roi-cross-attention-v1"
ROOT = Path(__file__).resolve().parents[2]


def complaint_tokens(text):
    mentions = [item for item in extract_mentions(text) if item["type"] != "finding"]
    measurements = [{**item, "category": item["key"]} for item in extract_measurements(text)]
    cues = sorted(mentions + measurements, key=lambda item: item["start"])
    ids = list(dict.fromkeys(VOCAB[(item["category"], item["status"])] for item in cues))[:MAX_TERMS]
    return torch.tensor([1, *ids, *([0] * (MAX_TERMS - len(ids)))], dtype=torch.long)


def normalized_regions(boxes, width, height):
    """Select the strongest valid boxes and keep training/inference geometry identical."""
    regions = []
    for x1, y1, x2, y2, score in sorted(boxes, key=lambda row: -row[4]):
        coords = [max(0., min(1., coord / size)) for coord, size in zip((x1, y1, x2, y2), (width, height, width, height))]
        if score >= 0.30 and coords[0] < coords[2] and coords[1] < coords[3]:
            regions.append(coords)
            if len(regions) == MAX_REGIONS:
                break
    regions.extend([[0., 0., 0., 0.]] * (MAX_REGIONS - len(regions)))
    return torch.tensor(regions, dtype=torch.float32)


def region_features(grid, boxes):
    valid = (boxes[..., 2] > boxes[..., 0]) & (boxes[..., 3] > boxes[..., 1])
    regions = grid.new_zeros((grid.shape[0], MAX_REGIONS, grid.shape[1]))
    rows, cols = valid.nonzero(as_tuple=True)
    if rows.numel():
        size = grid.new_tensor([grid.size(3), grid.size(2), grid.size(3), grid.size(2)])
        rois = torch.cat((rows.to(grid.dtype).unsqueeze(1), boxes[rows, cols] * size), dim=1)
        regions[rows, cols] = roi_align(grid, rois, output_size=(2, 2), sampling_ratio=2, aligned=True).mean((2, 3))
    return regions


def resnet_grid(model, x):
    x = model.maxpool(model.relu(model.bn1(model.conv1(x))))
    return model.layer4(model.layer3(model.layer2(model.layer1(x))))


class RegionalFusionNet(nn.Module):
    def __init__(self, mode="fusion"):
        super().__init__()
        self.mode = mode
        dim = 64
        self.image_projection = nn.Linear(512, dim)
        self.grid_position = nn.Parameter(torch.zeros(1, 49, dim))
        self.region_position = nn.Sequential(nn.Linear(4, dim), nn.GELU(), nn.Linear(dim, dim))
        self.text_projection = nn.Embedding(len(VOCAB) + 2, dim, padding_idx=0)
        self.text_position = nn.Parameter(torch.zeros(1, MAX_TERMS + 1, dim))
        self.image_to_text = nn.MultiheadAttention(dim, 4, dropout=.1, batch_first=True)
        self.text_to_image = nn.MultiheadAttention(dim, 4, dropout=.1, batch_first=True)
        self.image_norm = nn.LayerNorm(dim)
        self.text_norm = nn.LayerNorm(dim)
        self.image_head = nn.Sequential(nn.LayerNorm(dim), nn.Dropout(.15), nn.Linear(dim, len(LABELS)))
        self.fusion_head = nn.Sequential(nn.Linear(dim * 2, dim), nn.GELU(), nn.Dropout(.15), nn.Linear(dim, len(LABELS)))

    @staticmethod
    def pool(tokens, valid):
        return (tokens * valid.unsqueeze(-1)).sum(1) / valid.sum(1, keepdim=True).clamp(min=1)

    def forward(self, grid, regions, boxes, text, *, return_baseline=False):
        full_image = self.image_projection(grid.flatten(2).transpose(1, 2)) + self.grid_position
        image_mask = torch.ones_like(full_image[..., 0], dtype=torch.bool)
        image = full_image
        if self.mode != "image":
            roi_mask = (boxes[..., 2] > boxes[..., 0]) & (boxes[..., 3] > boxes[..., 1])
            roi = self.image_projection(regions) + self.region_position(boxes)
            image = torch.cat((full_image, roi), dim=1)
            image_mask = torch.cat((image_mask, roi_mask), dim=1)
        logits = self.image_head(self.pool(image, image_mask))
        if self.mode != "fusion":
            return logits

        text_mask = text != 0
        tokens = self.text_projection(text) + self.text_position
        matched_image = self.image_to_text(image, tokens, tokens, key_padding_mask=~text_mask, need_weights=False)[0]
        matched_text = self.text_to_image(tokens, image, image, key_padding_mask=~image_mask, need_weights=False)[0]
        image_summary = self.pool(self.image_norm(image + matched_image), image_mask)
        text_summary = self.pool(self.text_norm(tokens + matched_text), text_mask)
        text_present = text_mask[:, 1:].any(dim=1, keepdim=True)
        fused = logits + self.fusion_head(torch.cat((image_summary, text_summary), dim=1)) * text_present
        return (fused, logits) if return_baseline else fused


def load_fusion(model_versions, device):
    path = Path(os.getenv("MMADS_FUSION_MODEL_PATH") or ROOT / "models" / "regional_fusion_v1.pt")
    if not path.is_file():
        return None
    try:
        checkpoint = torch.load(path, weights_only=True, map_location="cpu")
        keys = ("preprocessing", "resnet18_sha256", "yolo_sha256")
        if (checkpoint["model_id"] != MODEL_ID or checkpoint["labels"] != list(LABELS)
                or any(not model_versions.get(key) or model_versions[key] != checkpoint["features"][key] for key in keys)):
            raise ValueError("Mismatch in detector, image encoder, or preprocessing")
        model = RegionalFusionNet()
        model.load_state_dict(checkpoint["state_dict"], strict=True)
        return model.eval().to(device)
    except (KeyError, OSError, RuntimeError, ValueError):
        logging.exception("区域融合权重无法加载")
        return None


@torch.inference_mode()
def predict_scores(model, grid, boxes, width, height, complaint, *, progress=None):
    coordinates = [(box["x1"], box["y1"], box["x2"], box["y2"], box["confidence"]) for box in boxes]
    regions = normalized_regions(coordinates, width, height).unsqueeze(0).to(grid.device)
    tokens = complaint_tokens(complaint).unsqueeze(0).to(grid.device)
    fused, baseline = model(grid, region_features(grid, regions), regions, tokens, return_baseline=True)
    if progress:
        progress("score")
    if not torch.isfinite(fused).all() or not torch.isfinite(baseline).all():
        raise ValueError("Fusion model returned non-finite scores")
    scores = torch.sigmoid(fused)[0].tolist()
    image_scores = torch.sigmoid(baseline)[0].tolist()
    return {
        "status": "completed",
        "model_id": MODEL_ID,
        "roi_count": int((regions[..., 2] > regions[..., 0]).sum().item()),
        "complaint_tokens": int((tokens[:, 1:] > 0).sum().item()),
        "scores": [{"class": key, "label": name, "score": round(score, 5),
                    "image_score": round(image_score, 5), "complaint_delta": round(score - image_score, 5)}
                   for (key, name), score, image_score in zip(LABELS.items(), scores, image_scores)],
    }
