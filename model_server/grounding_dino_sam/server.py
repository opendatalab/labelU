"""
LabelU Model Server — GroundingDINO + SAM

High-quality reference implementation for open-vocabulary detection
(GroundingDINO) paired with segmentation (Segment Anything).

Implements the LabelU auto-label model API protocol:
  POST /  →  { request_id, image_url, labels, constraints, prompt }
  Returns  →  { model, results: [{ toolName, label, result, score }], ... }

Quick start:
  pip install -r requirements.txt
  python server.py                        # default: 0.0.0.0:5000
  python server.py --port 5001 --device cuda
"""

from __future__ import annotations

import argparse
import io
import logging
import time
from typing import Any

import cv2
import httpx
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from PIL import Image
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("dino-sam-server")

app = FastAPI(title="LabelU GroundingDINO + SAM Model Server")

# ── globals (set in main) ─────────────────────────────────────────────
dino_model = None
dino_processor = None
sam_model = None
sam_processor = None
device = "cpu"

DINO_MODEL_ID = "IDEA-Research/grounding-dino-tiny"
SAM_MODEL_ID = "facebook/sam-vit-base"
MODEL_LABEL = "grounding-dino-tiny+sam-vit-base"

BOX_THRESHOLD = 0.25
TEXT_THRESHOLD = 0.25


# ── request / response schemas ────────────────────────────────────────
class LabelItem(BaseModel):
    name: str
    display_name: str | None = None
    color: str | None = None
    tool: str


class Constraints(BaseModel):
    allowed_tools: list[str] = []
    max_results_per_label: int = 100
    filter_by_labels: bool = False


class PredictRequest(BaseModel):
    request_id: str = ""
    image_url: str
    task: dict[str, Any] = {}
    labels: list[LabelItem] = []
    constraints: Constraints = Field(default_factory=Constraints)
    prompt: str | None = None


class ResultItem(BaseModel):
    toolName: str
    label: str
    result: dict[str, Any]
    score: float | None = None


class PredictResponse(BaseModel):
    model: str = MODEL_LABEL
    latency_ms: int = 0
    results: list[ResultItem] = []
    warning_message: str | None = None


# ── helpers ───────────────────────────────────────────────────────────
def _download_image(url: str) -> Image.Image:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
    return Image.open(io.BytesIO(resp.content)).convert("RGB")


def _build_text_prompt(
    labels: list[LabelItem],
    prompt: str | None,
    allowed: set[str] | None = None,
) -> str:
    """Build GroundingDINO dot-delimited text prompt, honoring explicit prompt overrides."""
    if prompt and prompt.strip():
        text = prompt.strip()
        return text if text.endswith(".") else f"{text} ."
    unique_names: list[str] = []
    seen_lower: set[str] = set()
    for lbl in labels:
        if allowed is not None and lbl.tool not in allowed:
            continue
        name = lbl.name.strip()
        key = name.lower()
        if not name or key in seen_lower:
            continue
        seen_lower.add(key)
        unique_names.append(name)
    if not unique_names:
        return ""
    return " . ".join(unique_names) + " ."


def _index_labels(
    labels: list[LabelItem],
    allowed: set[str] | None,
) -> dict[str, list[LabelItem]]:
    """Map lowercased label name -> all matching configured LabelItems (preserving casing & multi-tool mappings)."""
    mapping: dict[str, list[LabelItem]] = {}
    for lbl in labels:
        if allowed is not None and lbl.tool not in allowed:
            continue
        key = lbl.name.strip().lower()
        if not key:
            continue
        entries = mapping.setdefault(key, [])
        if not any(existing.tool == lbl.tool and existing.name == lbl.name for existing in entries):
            entries.append(lbl)
    return mapping


def _detect_objects(
    image: Image.Image,
    text_prompt: str,
    box_threshold: float = BOX_THRESHOLD,
    text_threshold: float = TEXT_THRESHOLD,
) -> tuple[list[list[float]], list[str], list[float]]:
    """Run GroundingDINO detection. Returns (boxes_xyxy_abs, labels, scores)."""
    inputs = dino_processor(images=image, text=text_prompt, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = dino_model(**inputs)

    post = dino_processor.post_process_grounded_object_detection(
        outputs,
        inputs.input_ids,
        threshold=box_threshold,
        text_threshold=text_threshold,
        target_sizes=[image.size[::-1]],
    )[0]

    boxes = post["boxes"].cpu().numpy().tolist()
    labels_out = post["labels"]
    scores = post["scores"].cpu().numpy().tolist()
    return boxes, labels_out, scores


def _segment_box(image: Image.Image, box_xyxy: list[float]) -> np.ndarray | None:
    """Run SAM on a single bounding box prompt. Returns binary mask."""
    if sam_model is None:
        return None

    input_boxes = [[box_xyxy]]
    inputs = sam_processor(image, input_boxes=input_boxes, return_tensors="pt").to(device)
    with torch.inference_mode():
        outputs = sam_model(**inputs, multimask_output=False)

    mask = sam_processor.image_processor.post_process_masks(
        outputs.pred_masks.cpu(),
        inputs["original_sizes"].cpu(),
        inputs["reshaped_input_sizes"].cpu(),
    )[0]

    mask_np = (mask[0, 0].numpy() > 0).astype(np.uint8)
    return mask_np


def _mask_to_polygon(mask: np.ndarray) -> list[dict[str, float]]:
    """Extract the largest contour as simplified polygon points."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    largest = max(contours, key=cv2.contourArea)
    epsilon = 0.005 * cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, epsilon, True)
    return [{"x": float(pt[0][0]), "y": float(pt[0][1])} for pt in approx]


def _bbox_to_rect(box_xyxy: list[float]) -> dict[str, float]:
    x1, y1, x2, y2 = (float(v) for v in box_xyxy)
    return {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}


def _bbox_to_polygon(box_xyxy: list[float]) -> dict[str, Any]:
    """Convert [x1, y1, x2, y2] into a valid 4-corner polygon result payload."""
    x1, y1, x2, y2 = (float(v) for v in box_xyxy)
    return {
        "type": "line",
        "points": [
            {"x": x1, "y": y1},
            {"x": x2, "y": y1},
            {"x": x2, "y": y2},
            {"x": x1, "y": y2},
        ],
    }


def _bbox_to_point(box_xyxy: list[float]) -> dict[str, float]:
    x1, y1, x2, y2 = (float(v) for v in box_xyxy)
    return {"x": (x1 + x2) / 2.0, "y": (y1 + y2) / 2.0}


def _format_detection_for_tool(
    image: Image.Image,
    tool: str,
    label: str,
    box: list[float],
    score: float,
) -> ResultItem | None:
    """Format a detected box for the requested LabelU tool type."""
    rounded_score = round(float(score), 4)
    if tool == "polygonTool":
        if sam_model is not None:
            mask = _segment_box(image, box)
            if mask is not None:
                points = _mask_to_polygon(mask)
                if len(points) >= 3:
                    return ResultItem(
                        toolName="polygonTool",
                        label=label,
                        result={"type": "line", "points": points},
                        score=rounded_score,
                    )
        return ResultItem(
            toolName="polygonTool",
            label=label,
            result=_bbox_to_polygon(box),
            score=rounded_score,
        )
    if tool == "rectTool":
        return ResultItem(
            toolName="rectTool",
            label=label,
            result=_bbox_to_rect(box),
            score=rounded_score,
        )
    if tool == "pointTool":
        return ResultItem(
            toolName="pointTool",
            label=label,
            result=_bbox_to_point(box),
            score=rounded_score,
        )
    return None


def _build_results(
    image: Image.Image,
    boxes: list[list[float]],
    det_labels: list[str],
    scores: list[float],
    labels: list[LabelItem],
    allowed: set[str] | None,
    max_per: int,
    filter_labels: bool,
) -> list[ResultItem]:
    """Map raw GroundingDINO detections onto configured tools, preserving original label casing."""
    label_entries_by_norm = _index_labels(labels, allowed)
    default_tool = "rectTool"
    if allowed is not None and default_tool not in allowed:
        default_tool = next(
            (t for t in ("polygonTool", "pointTool") if t in allowed),
            next(iter(allowed), "rectTool"),
        )

    results: list[ResultItem] = []
    counts: dict[tuple[str, str], int] = {}

    for box, det_label, score in zip(boxes, det_labels, scores):
        raw_label = det_label.strip()
        norm = raw_label.lower()
        matched_items = label_entries_by_norm.get(norm, [])

        if matched_items:
            targets = [(item.tool, item.name) for item in matched_items]
        elif filter_labels:
            continue
        else:
            if allowed is not None and default_tool not in allowed:
                continue
            targets = [(default_tool, raw_label)]

        for tool, canonical_label in targets:
            count_key = (tool, canonical_label)
            if counts.get(count_key, 0) >= max_per:
                continue
            formatted = _format_detection_for_tool(image, tool, canonical_label, box, score)
            if formatted is not None:
                counts[count_key] = counts.get(count_key, 0) + 1
                results.append(formatted)

    return results


# ── main endpoint ─────────────────────────────────────────────────────
@app.post("/", response_model=PredictResponse)
def predict(req: PredictRequest) -> PredictResponse:
    start = time.perf_counter()
    try:
        image = _download_image(req.image_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to download image: {exc}")

    allowed = set(req.constraints.allowed_tools) if req.constraints.allowed_tools else None
    text_prompt = _build_text_prompt(req.labels, req.prompt, allowed=allowed)
    if not text_prompt:
        latency = int((time.perf_counter() - start) * 1000)
        return PredictResponse(model=MODEL_LABEL, latency_ms=latency, results=[])

    boxes, det_labels, scores = _detect_objects(image, text_prompt)
    results = _build_results(
        image=image,
        boxes=boxes,
        det_labels=det_labels,
        scores=scores,
        labels=req.labels,
        allowed=allowed,
        max_per=req.constraints.max_results_per_label,
        filter_labels=req.constraints.filter_by_labels,
    )

    latency = int((time.perf_counter() - start) * 1000)
    warning = None if sam_model else "SAM not loaded; polygon results use 4-corner bounding polygons"
    return PredictResponse(model=MODEL_LABEL, latency_ms=latency, results=results, warning_message=warning)


@app.get("/health")
async def health():
    return {"status": "ok", "model": MODEL_LABEL, "device": device, "sam_loaded": sam_model is not None}


# ── entrypoint ────────────────────────────────────────────────────────
def main():
    global dino_model, dino_processor, sam_model, sam_processor, device
    global BOX_THRESHOLD, TEXT_THRESHOLD

    parser = argparse.ArgumentParser(description="LabelU GroundingDINO + SAM Model Server")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    parser.add_argument("--no-sam", action="store_true", help="Disable SAM (detection only)")
    parser.add_argument("--box-threshold", type=float, default=BOX_THRESHOLD)
    parser.add_argument("--text-threshold", type=float, default=TEXT_THRESHOLD)
    args = parser.parse_args()

    device = args.device
    BOX_THRESHOLD = args.box_threshold
    TEXT_THRESHOLD = args.text_threshold

    from transformers import AutoModelForZeroShotObjectDetection, AutoProcessor as AP

    logger.info("Loading GroundingDINO (%s) on %s ...", DINO_MODEL_ID, device)
    dino_processor = AP.from_pretrained(DINO_MODEL_ID)
    dino_model = AutoModelForZeroShotObjectDetection.from_pretrained(DINO_MODEL_ID).to(device).eval()
    logger.info("GroundingDINO loaded.")

    if not args.no_sam:
        from transformers import SamModel, SamProcessor
        logger.info("Loading SAM (%s) on %s ...", SAM_MODEL_ID, device)
        sam_processor = SamProcessor.from_pretrained(SAM_MODEL_ID)
        sam_model = SamModel.from_pretrained(SAM_MODEL_ID).to(device).eval()
        logger.info("SAM loaded.")
    else:
        logger.info("SAM disabled (--no-sam).")

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
