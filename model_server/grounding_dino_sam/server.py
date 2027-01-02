"""
LabelU Model Server — GroundingDINO + SAM

High-quality reference implementation for open-vocabulary detection
(GroundingDINO) paired with segmentation (Segment Anything), including
interactive click/box segmentation with an LRU per-image SAM embedding cache.

Implements the LabelU auto-label model API protocol:
  POST / or /predict              →  { request_id, image_url, labels, constraints, prompt }
  POST /predict/interactive       →  { request_id, image_url, points, box, tool, label, epsilon }
  Returns                         →  { model, results: [{ toolName, label, result, score }], ... }

Quick start:
  pip install -r requirements.txt
  python server.py                        # default: 0.0.0.0:5000
  python server.py --port 5001 --device cuda
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
import hashlib
import io
import logging
import math
import threading
import time
from typing import Any, Literal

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
DEFAULT_EPSILON = 0.005
EMBEDDING_CACHE_MAXSIZE = 8


class _LRUEmbeddingCache:
    """Thread-safe LRU cache for per-image SAM embeddings keyed by sha256(image_bytes)."""

    def __init__(self, maxsize: int = EMBEDDING_CACHE_MAXSIZE) -> None:
        self.maxsize = maxsize
        self._lock = threading.Lock()
        self._entries: OrderedDict[str, Any] = OrderedDict()

    def get(self, key: str) -> Any | None:
        with self._lock:
            if key not in self._entries:
                return None
            self._entries.move_to_end(key)
            return self._entries[key]

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._entries[key] = value
            self._entries.move_to_end(key)
            while len(self._entries) > self.maxsize:
                self._entries.popitem(last=False)

    def get_or_compute(self, key: str, compute_fn) -> tuple[Any, bool]:
        cached = self.get(key)
        if cached is not None:
            return cached, True
        value = compute_fn()
        self.put(key, value)
        return value, False

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)


EMBEDDING_CACHE = _LRUEmbeddingCache(maxsize=EMBEDDING_CACHE_MAXSIZE)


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
    box_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    text_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    epsilon: float | None = None


class PredictRequest(BaseModel):
    request_id: str = ""
    image_url: str
    task: dict[str, Any] = {}
    labels: list[LabelItem] = []
    constraints: Constraints = Field(default_factory=Constraints)
    prompt: str | None = None
    box_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    text_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    epsilon: float | None = None


class InteractivePoint(BaseModel):
    x: float
    y: float
    label: Literal[0, 1]


class InteractiveBox(BaseModel):
    x1: float
    y1: float
    x2: float
    y2: float


class InteractivePredictRequest(BaseModel):
    request_id: str = ""
    image_url: str
    points: list[InteractivePoint] = []
    box: InteractiveBox | None = None
    tool: Literal["polygonTool", "rectTool"] = "polygonTool"
    label: str | None = None
    epsilon: float = DEFAULT_EPSILON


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


class InteractivePredictResponse(BaseModel):
    model: str = MODEL_LABEL
    latency_ms: int = 0
    results: list[ResultItem] = []
    cache_hit: bool = False
    warning_message: str | None = None


# ── helpers ───────────────────────────────────────────────────────────
def _clamp_epsilon(epsilon: float | None, default: float = DEFAULT_EPSILON) -> float:
    if epsilon is None or isinstance(epsilon, bool) or not math.isfinite(epsilon):
        return default
    return max(0.0, min(0.05, float(epsilon)))


def _image_cache_key(image: Image.Image) -> str:
    raw = getattr(image, "_raw_bytes", None)
    if isinstance(raw, (bytes, bytearray)):
        return hashlib.sha256(raw).hexdigest()
    digest = hashlib.sha256()
    digest.update(f"{image.mode}:{image.size[0]}x{image.size[1]}:".encode("ascii"))
    digest.update(image.tobytes())
    return digest.hexdigest()


def _download_image(url: str) -> Image.Image:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
    raw = resp.content
    img = Image.open(io.BytesIO(raw)).convert("RGB")
    img._raw_bytes = raw
    return img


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


def _encode_sam_image(image: Image.Image) -> dict[str, Any]:
    """Compute and package SAM image embeddings for reuse across multiple prompts."""
    img_inputs = sam_processor(image, return_tensors="pt").to(device)
    with torch.inference_mode():
        image_embeddings = sam_model.get_image_embeddings(img_inputs["pixel_values"])
    return {
        "image_embeddings": image_embeddings,
        "original_sizes": img_inputs["original_sizes"].cpu(),
        "reshaped_input_sizes": img_inputs["reshaped_input_sizes"].cpu(),
    }


def _get_or_encode_sam_image(image: Image.Image) -> tuple[dict[str, Any], bool]:
    key = _image_cache_key(image)
    return EMBEDDING_CACHE.get_or_compute(key, lambda: _encode_sam_image(image))


def _select_best_mask(mask_tensor: Any, iou_scores: Any = None) -> tuple[np.ndarray, float | None]:
    """Select the highest-IoU mask from SAM post-processed mask output."""
    if hasattr(mask_tensor, "numpy"):
        mask_arr = mask_tensor.numpy()
    else:
        mask_arr = np.asarray(mask_tensor)

    # Expected shapes: [1, M, H, W] or [M, H, W] or [H, W]
    if mask_arr.ndim == 4:
        mask_arr = mask_arr[0]
    if mask_arr.ndim == 2:
        best_mask = mask_arr
        best_score = None
    else:
        best_idx = 0
        best_score = None
        if iou_scores is not None:
            scores_arr = (
                iou_scores.cpu().numpy()
                if hasattr(iou_scores, "cpu")
                else np.asarray(iou_scores)
            ).reshape(-1)
            if len(scores_arr) > 0:
                best_idx = int(np.argmax(scores_arr[: len(mask_arr)]))
                best_score = round(float(scores_arr[best_idx]), 4)
        best_mask = mask_arr[best_idx]

    return (best_mask > 0).astype(np.uint8), best_score


def _segment_box(image: Image.Image, box_xyxy: list[float]) -> np.ndarray | None:
    """Run SAM on a single bounding box prompt, reusing cached image embeddings when available."""
    if sam_model is None:
        return None

    input_boxes = [[box_xyxy]]
    if hasattr(sam_model, "get_image_embeddings"):
        cached, _ = _get_or_encode_sam_image(image)
        prompt_inputs = sam_processor(image, input_boxes=input_boxes, return_tensors="pt").to(device)
        with torch.inference_mode():
            outputs = sam_model(
                image_embeddings=cached["image_embeddings"],
                input_boxes=prompt_inputs["input_boxes"],
                multimask_output=False,
            )
        mask = sam_processor.image_processor.post_process_masks(
            outputs.pred_masks.cpu(),
            cached["original_sizes"],
            cached["reshaped_input_sizes"],
        )[0]
    else:
        inputs = sam_processor(image, input_boxes=input_boxes, return_tensors="pt").to(device)
        with torch.inference_mode():
            outputs = sam_model(**inputs, multimask_output=False)
        mask = sam_processor.image_processor.post_process_masks(
            outputs.pred_masks.cpu(),
            inputs["original_sizes"].cpu(),
            inputs["reshaped_input_sizes"].cpu(),
        )[0]

    mask_np, _ = _select_best_mask(mask)
    return mask_np


def _segment_interactive(
    image: Image.Image,
    points: list[InteractivePoint],
    box: InteractiveBox | None,
) -> tuple[np.ndarray | None, float | None, bool]:
    """Run interactive SAM decoding reusing the LRU per-image embedding cache."""
    cached, cache_hit = _get_or_encode_sam_image(image)

    proc_kwargs: dict[str, Any] = {"return_tensors": "pt"}
    if points:
        proc_kwargs["input_points"] = [[[pt.x, pt.y] for pt in points]]
        proc_kwargs["input_labels"] = [[pt.label for pt in points]]
    if box is not None:
        proc_kwargs["input_boxes"] = [[[box.x1, box.y1, box.x2, box.y2]]]

    prompt_inputs = sam_processor(image, **proc_kwargs).to(device)
    model_kwargs: dict[str, Any] = {
        "image_embeddings": cached["image_embeddings"],
        "multimask_output": True,
    }
    for key in ("input_points", "input_labels", "input_boxes"):
        if key in prompt_inputs:
            model_kwargs[key] = prompt_inputs[key]

    with torch.inference_mode():
        outputs = sam_model(**model_kwargs)

    post_masks = sam_processor.image_processor.post_process_masks(
        outputs.pred_masks.cpu(),
        cached["original_sizes"],
        cached["reshaped_input_sizes"],
    )[0]

    mask_np, best_score = _select_best_mask(post_masks, getattr(outputs, "iou_scores", None))
    return mask_np, best_score, cache_hit


def _mask_to_polygon(mask: np.ndarray, epsilon: float = DEFAULT_EPSILON) -> list[dict[str, float]]:
    """Extract the largest contour as simplified polygon points."""
    mask_uint8 = (np.asarray(mask) > 0).astype(np.uint8)
    if mask_uint8.ndim > 2:
        mask_uint8 = np.squeeze(mask_uint8)
    if mask_uint8.ndim != 2:
        return []
    contours, _ = cv2.findContours(mask_uint8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return []
    largest = max(contours, key=cv2.contourArea)
    eps_ratio = _clamp_epsilon(epsilon)
    eps = eps_ratio * cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, eps, True)
    return [{"x": float(pt[0][0]), "y": float(pt[0][1])} for pt in approx]


def _mask_to_rect(mask: np.ndarray) -> dict[str, float] | None:
    """Compute tight {x, y, width, height} bounding box from a binary mask."""
    mask_arr = np.asarray(mask) > 0
    if mask_arr.ndim > 2:
        mask_arr = np.squeeze(mask_arr)
    if mask_arr.ndim != 2:
        return None
    ys, xs = np.nonzero(mask_arr)
    if len(xs) == 0:
        return None
    x1, x2 = float(xs.min()), float(xs.max())
    y1, y2 = float(ys.min()), float(ys.max())
    return {"x": x1, "y": y1, "width": max(1.0, x2 - x1), "height": max(1.0, y2 - y1)}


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
    epsilon: float = DEFAULT_EPSILON,
) -> ResultItem | None:
    """Format a detected box for the requested LabelU tool type."""
    rounded_score = round(float(score), 4)
    if tool == "polygonTool":
        if sam_model is not None:
            mask = _segment_box(image, box)
            if mask is not None:
                points = _mask_to_polygon(mask, epsilon=epsilon)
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
    epsilon: float = DEFAULT_EPSILON,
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
            formatted = _format_detection_for_tool(
                image, tool, canonical_label, box, score, epsilon=epsilon
            )
            if formatted is not None:
                counts[count_key] = counts.get(count_key, 0) + 1
                results.append(formatted)

    return results


# ── main endpoints ────────────────────────────────────────────────────
@app.post("/", response_model=PredictResponse)
@app.post("/predict", response_model=PredictResponse)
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

    box_threshold = (
        req.box_threshold
        if req.box_threshold is not None
        else (req.constraints.box_threshold if req.constraints.box_threshold is not None else BOX_THRESHOLD)
    )
    text_threshold = (
        req.text_threshold
        if req.text_threshold is not None
        else (req.constraints.text_threshold if req.constraints.text_threshold is not None else TEXT_THRESHOLD)
    )
    epsilon = _clamp_epsilon(
        req.epsilon if req.epsilon is not None else req.constraints.epsilon
    )

    boxes, det_labels, scores = _detect_objects(
        image,
        text_prompt,
        box_threshold=box_threshold,
        text_threshold=text_threshold,
    )
    results = _build_results(
        image=image,
        boxes=boxes,
        det_labels=det_labels,
        scores=scores,
        labels=req.labels,
        allowed=allowed,
        max_per=req.constraints.max_results_per_label,
        filter_labels=req.constraints.filter_by_labels,
        epsilon=epsilon,
    )

    latency = int((time.perf_counter() - start) * 1000)
    warning = None if sam_model else "SAM not loaded; polygon results use 4-corner bounding polygons"
    return PredictResponse(model=MODEL_LABEL, latency_ms=latency, results=results, warning_message=warning)


@app.post("/predict/interactive", response_model=InteractivePredictResponse)
def predict_interactive(req: InteractivePredictRequest) -> InteractivePredictResponse:
    start = time.perf_counter()
    if sam_model is None:
        raise HTTPException(
            status_code=501,
            detail="SAM model is not loaded (--no-sam); interactive segmentation unavailable",
        )
    if not req.points and req.box is None:
        raise HTTPException(
            status_code=400,
            detail="At least one point or a bounding box must be provided",
        )

    try:
        image = _download_image(req.image_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to download image: {exc}")

    epsilon = _clamp_epsilon(req.epsilon)
    mask, score, cache_hit = _segment_interactive(image, req.points, req.box)

    results: list[ResultItem] = []
    label_val = req.label or ""
    if req.tool == "rectTool":
        rect = _mask_to_rect(mask) if mask is not None else None
        if rect is None and req.box is not None:
            rect = _bbox_to_rect([req.box.x1, req.box.y1, req.box.x2, req.box.y2])
        if rect is not None:
            results.append(
                ResultItem(
                    toolName="rectTool",
                    label=label_val,
                    result=rect,
                    score=score,
                )
            )
    else:
        points = _mask_to_polygon(mask, epsilon=epsilon) if mask is not None else []
        if len(points) >= 3:
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=label_val,
                    result={"type": "line", "points": points},
                    score=score,
                )
            )
        elif req.box is not None:
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=label_val,
                    result=_bbox_to_polygon([req.box.x1, req.box.y1, req.box.x2, req.box.y2]),
                    score=score,
                )
            )

    latency = int((time.perf_counter() - start) * 1000)
    return InteractivePredictResponse(
        model=MODEL_LABEL,
        latency_ms=latency,
        results=results,
        cache_hit=cache_hit,
    )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": MODEL_LABEL,
        "device": device,
        "sam_loaded": sam_model is not None,
        "embedding_cache_size": len(EMBEDDING_CACHE),
    }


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
