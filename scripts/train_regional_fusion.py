"""Train and evaluate the nine-label head from the local IU X-Ray pairing cache."""
import argparse
import csv
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.utils.data import DataLoader, TensorDataset
from torchvision import models, transforms

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules.diagnosis_engine.regional_fusion import (  # noqa: E402
    LABELS, MODEL_ID, RegionalFusionNet, complaint_tokens, normalized_regions, region_features, resnet_grid,
)
from modules.image_analysis.image_processor import PREPROCESS_PROFILE, prepare_chest_image  # noqa: E402
from utils.file_utils import get_file_hash  # noqa: E402


def read_pairs(directory):
    with (directory / "meta.csv").open(encoding="utf-8-sig", newline="") as source:
        metadata = {row["doc_id"]: row for row in csv.DictReader(source)}
    detections = json.loads((directory / "yolo_boxes.json").read_text(encoding="utf-8"))
    cases = {case["idx"]: case for case in detections["cases"]}
    with (directory / "img_index.csv").open(encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))
    pairs = []
    for row in rows:
        case = cases[int(row["idx"])]
        member = row["members"].split("|")[0]
        if (case["study_key"], case["split"]) != (row["study_key"], row["split"]):
            raise ValueError(f"Detection cache does not match {row['study_key']}")
        first = next(image for image in case["images"] if image["member"] == member)
        record = metadata[row["doc_id"]]
        boxes = [(x1, y1, x2, y2, conf) for x1, y1, x2, y2, _, conf in first["boxes"]]
        pairs.append((member, row["split"], complaint_tokens(record["indication"]),
                      normalized_regions(boxes, first["w"], first["h"]), [float(record[key]) for key in LABELS]))
    return pairs


def feature_dataset(directory, weights, pairs):
    encoder = models.resnet18(weights=None, num_classes=2).eval()
    encoder.load_state_dict(torch.load(weights, weights_only=True, map_location="cpu"))
    transform = transforms.Compose([transforms.ToTensor(), transforms.Normalize([.485, .456, .406], [.229, .224, .225])])
    globals_, regions_ = [], []
    with ZipFile(directory / "image.zip") as archive, torch.inference_mode():
        for offset in range(0, len(pairs), 24):
            batch = pairs[offset:offset + 24]
            pixels = []
            for member, *_ in batch:
                with Image.open(BytesIO(archive.read(member))) as image:
                    pixels.append(transform(prepare_chest_image(image)))
            grid = resnet_grid(encoder, torch.stack(pixels))
            globals_.append(grid.half())
            regions_.append(region_features(grid, torch.stack([row[3] for row in batch])).half())
            if (offset // 24) % 10 == 0:
                print(f"ResNet18 / ROI features {min(offset + len(batch), len(pairs))}/{len(pairs)}", flush=True)
    return TensorDataset(torch.cat(globals_), torch.cat(regions_), torch.stack([row[3] for row in pairs]),
                         torch.stack([row[2] for row in pairs]), torch.tensor([row[4] for row in pairs]))


def metrics(model, loader):
    samples, scores = [], []
    model.eval()
    with torch.no_grad():
        for grid, roi, boxes, text, labels in loader:
            samples.append(labels.bool().numpy())
            scores.append(model(grid.float(), roi.float(), boxes, text).numpy())
    targets, predictions = np.concatenate(samples), np.concatenate(scores)
    per_class = {}
    for index, name in enumerate(LABELS):
        positive = predictions[targets[:, index], index]
        negative = np.sort(predictions[~targets[:, index], index])
        if len(positive) and len(negative):
            left = np.searchsorted(negative, positive, side="left")
            right = np.searchsorted(negative, positive, side="right")
            per_class[name] = round(float((left + right).mean() / (2 * len(negative))), 5)
    return {"macro_auroc": round(float(np.mean(list(per_class.values()))), 5), "per_class": per_class,
            "positive_counts": dict(zip(LABELS, targets.sum(axis=0).tolist()))}


def fit(mode, dataset, splits, epochs, seed):
    torch.manual_seed(seed)
    loaders = {name: DataLoader(torch.utils.data.Subset(dataset, indices), batch_size=48, shuffle=name == "train")
               for name, indices in splits.items()}
    model = RegionalFusionNet(mode)
    positives = dataset.tensors[-1][splits["train"]].sum(0)
    criterion = nn.BCEWithLogitsLoss(pos_weight=((len(splits["train"]) - positives) / positives.clamp(min=1)).clamp(1, 16))
    optimizer = torch.optim.AdamW(model.parameters(), lr=.001, weight_decay=.015)
    best_state, best_auc = None, -1.
    stale_epochs = 0
    for epoch in range(1, epochs + 1):
        model.train()
        for grid, roi, boxes, text, labels in loaders["train"]:
            if mode == "fusion":
                text[torch.rand(len(text)) < .25, 1:] = 0
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(model(grid.float(), roi.float(), boxes, text), labels)
            loss.backward()
            optimizer.step()
        validation = metrics(model, loaders["val"])["macro_auroc"]
        print(f"{mode} {epoch:02d}/{epochs} validation macro AUROC={validation:.5f}", flush=True)
        if validation > best_auc:
            best_auc = validation
            best_state = {key: value.detach().clone() for key, value in model.state_dict().items()}
            stale_epochs = 0
        else:
            stale_epochs += 1
            if stale_epochs == 5:
                break
    model.load_state_dict(best_state)
    return best_state, {"val_macro_auroc": best_auc, "test": metrics(model, loaders["test"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--weights", type=Path, default=ROOT / "models" / "pneumonia_resnet18.pth")
    parser.add_argument("--detector", type=Path, default=ROOT / "models" / "chestx10_v1.pt")
    parser.add_argument("--output", type=Path, default=ROOT / "models" / "regional_fusion_v1.pt")
    parser.add_argument("--metrics", type=Path, default=ROOT / ".local-run" / "regional-fusion-metrics.json")
    parser.add_argument("--epochs", type=int, default=18)
    parser.add_argument("--threads", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    pairs = read_pairs(args.data)
    splits = {name: [index for index, row in enumerate(pairs) if row[1] == name] for name in ("train", "val", "test")}
    dataset = feature_dataset(args.data, args.weights, pairs)
    summary = {"dataset": "IU X-Ray / single indexed view per study", "study_split": {key: len(rows) for key, rows in splits.items()},
               "seed": args.seed, "with_roi": sum(bool(pair[3].any()) for pair in pairs),
               "with_recognized_complaint": sum(bool((pair[2][1:] != 0).any()) for pair in pairs)}
    for mode in ("fusion", "image", "roi"):
        state, summary[mode] = fit(mode, dataset, splits, args.epochs, args.seed)
        if mode == "fusion":
            args.output.parent.mkdir(parents=True, exist_ok=True)
            torch.save({"model_id": MODEL_ID, "state_dict": state, "labels": list(LABELS),
                        "features": {"resnet18_sha256": get_file_hash(str(args.weights), "sha256"),
                                     "yolo_sha256": get_file_hash(str(args.detector), "sha256"),
                                     "preprocessing": PREPROCESS_PROFILE}}, args.output)
        print(mode, summary[mode], flush=True)
    args.metrics.parent.mkdir(parents=True, exist_ok=True)
    args.metrics.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
