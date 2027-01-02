"""
LabelU Model Server — SAM 3 (Segment Anything with Concepts)

Uses Meta SAM 3 for unified open-vocabulary detection + segmentation,
plus interactive point/box segmentation backed by a thread-safe LRU
per-image embedding cache.

Implements the LabelU auto-label model API protocol:
  POST / or /predict        ->  { request_id, image_url, labels, constraints, prompt }
  POST /predict/interactive ->  { request_id, image_url, points, box, tool, label, epsilon }
  Returns                   ->  { model, results: [{ toolName, label, result, score }], ... }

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
logger = logging.getLogger("sam3-server")

app = FastAPI(title="LabelU SAM 3 Model Server")

# -- globals (set in main) ---------------------------------------------------
sam3_model = None
sam3_processor = None
device = "cpu"

MODEL_NAME = "sam3"
DEFAULT_EPSILON = 0.005
EMBEDDING_CACHE_MAXSIZE = 8


class _LRUEmbeddingCache:
    """Thread-safe LRU cache for SAM 3 image states keyed by sha256(image_bytes)."""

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


# -- request / response schemas ----------------------------------------------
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
    model: str = MODEL_NAME
    latency_ms: int = 0
    results: list[ResultItem] = []
    warning_message: str | None = None


class InteractivePredictResponse(BaseModel):
    model: str = MODEL_NAME
    latency_ms: int = 0
    results: list[ResultItem] = []
    cache_hit: bool = False
    warning_message: str | None = None


# -- helpers ------------------------------------------------------------------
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


def _get_or_encode_image(image: Image.Image) -> tuple[Any, bool]:
    """Fetch or compute SAM 3 image embeddings via LRU cache, returning a shallow copy of dict state."""
    key = _image_cache_key(image)
    base_state, cache_hit = EMBEDDING_CACHE.get_or_compute(
        key, lambda: sam3_processor.set_image(image)
    )
    state = dict(base_state) if isinstance(base_state, dict) else base_state
    return state, cache_hit


def _box_to_xyxy(box: list[float] | torch.Tensor) -> tuple[float, float, float, float]:
    if isinstance(box, torch.Tensor):
        box = box.cpu().tolist()
    x1, y1, x2, y2 = (float(v) for v in box)
    return x1, y1, x2, y2


def _bbox_to_rect(box: list[float] | torch.Tensor) -> dict[str, float]:
    """Convert [x1, y1, x2, y2] to {x, y, width, height}."""
    x1, y1, x2, y2 = _box_to_xyxy(box)
    return {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}


def _bbox_to_polygon(box: list[float] | torch.Tensor) -> dict[str, Any]:
    """Convert [x1, y1, x2, y2] into a valid 4-corner polygon result payload."""
    x1, y1, x2, y2 = _box_to_xyxy(box)
    return {
        "type": "line",
        "points": [
            {"x": x1, "y": y1},
            {"x": x2, "y": y1},
            {"x": x2, "y": y2},
            {"x": x1, "y": y2},
        ],
    }


def _bbox_to_point(box: list[float] | torch.Tensor) -> dict[str, float]:
    x1, y1, x2, y2 = _box_to_xyxy(box)
    return {"x": (x1 + x2) / 2.0, "y": (y1 + y2) / 2.0}


def _mask_to_polygon(
    mask: np.ndarray | torch.Tensor,
    epsilon: float = DEFAULT_EPSILON,
) -> list[dict[str, float]]:
    """Extract the largest contour as simplified polygon points."""
    if isinstance(mask, torch.Tensor):
        mask = mask.cpu().numpy()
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


def _mask_to_rect(mask: np.ndarray | torch.Tensor) -> dict[str, float] | None:
    if isinstance(mask, torch.Tensor):
        mask = mask.cpu().numpy()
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


def _resolve_prompt_targets(req: PredictRequest, allowed: set[str] | None) -> list[tuple[str, LabelItem]]:
    """Resolve (query_prompt, LabelItem) pairs while preserving original label casing."""
    eligible = [
        lbl for lbl in req.labels
        if lbl.name.strip() and (allowed is None or lbl.tool in allowed)
    ]
    override = req.prompt.strip() if req.prompt and req.prompt.strip() else None
    if override is None:
        return [(lbl.name, lbl) for lbl in eligible]

    matched = [lbl for lbl in eligible if lbl.name.strip().lower() == override.lower()]
    if matched:
        return [(override, lbl) for lbl in matched]

    if len(eligible) == 1:
        return [(override, eligible[0])]

    if req.constraints.filter_by_labels:
        return []

    supported = ("rectTool", "polygonTool", "pointTool")
    default_tool = next(
        (lbl.tool for lbl in eligible if lbl.tool in supported),
        next((t for t in supported if allowed is None or t in allowed), "rectTool"),
    )
    return [(override, LabelItem(name=override, tool=default_tool))]


def _detect_and_segment(
    inference_state: Any,
    query_prompt: str,
    label: LabelItem,
    max_per_label: int,
    *,
    score_threshold: float | None = None,
    epsilon: float = DEFAULT_EPSILON,
) -> list[ResultItem]:
    """Run SAM 3 text-prompted detection + segmentation reusing a pre-encoded image state."""
    state = dict(inference_state) if isinstance(inference_state, dict) else inference_state
    output = sam3_processor.set_text_prompt(
        state=state,
        prompt=query_prompt,
    )

    masks = output.get("masks")       # [N, H, W]
    boxes = output.get("boxes")       # [N, 4] xyxy
    scores = output.get("scores")     # [N]

    if boxes is None or len(boxes) == 0:
        return []

    results: list[ResultItem] = []

    for i in range(len(boxes)):
        if len(results) >= max_per_label:
            break
        raw_score = float(scores[i]) if scores is not None and i < len(scores) else None
        if score_threshold is not None and raw_score is not None and raw_score < score_threshold:
            continue
        score = round(raw_score, 4) if raw_score is not None else None

        if label.tool == "polygonTool":
            if masks is not None and i < len(masks):
                points = _mask_to_polygon(masks[i], epsilon=epsilon)
                if len(points) >= 3:
                    results.append(ResultItem(
                        toolName="polygonTool",
                        label=label.name,
                        result={"type": "line", "points": points},
                        score=score,
                    ))
                    continue
            results.append(ResultItem(
                toolName="polygonTool",
                label=label.name,
                result=_bbox_to_polygon(boxes[i]),
                score=score,
            ))
            continue

        if label.tool == "rectTool":
            results.append(ResultItem(
                toolName="rectTool",
                label=label.name,
                result=_bbox_to_rect(boxes[i]),
                score=score,
            ))
            continue

        if label.tool == "pointTool":
            results.append(ResultItem(
                toolName="pointTool",
                label=label.name,
                result=_bbox_to_point(boxes[i]),
                score=score,
            ))

    return results


def _segment_interactive(
    image: Image.Image,
    points: list[InteractivePoint],
    box: InteractiveBox | None,
) -> tuple[Any | None, float | None, Any | None, bool]:
    """Run SAM 3 geometric prompt decoding reusing the cached image state."""
    state, cache_hit = _get_or_encode_image(image)
    img_w, img_h = image.size
    safe_w = max(float(img_w), 1.0)
    safe_h = max(float(img_h), 1.0)

    output: dict[str, Any] | None = None
    if hasattr(sam3_processor, "predict_interactive"):
        output = sam3_processor.predict_interactive(
            state=state,
            points=[{"x": pt.x, "y": pt.y, "label": pt.label} for pt in points],
            box=box.model_dump() if box is not None else None,
        )
    elif hasattr(sam3_processor, "add_geometric_prompt") or hasattr(sam3_processor, "add_point_prompt"):
        if box is not None and hasattr(sam3_processor, "add_geometric_prompt"):
            cx = ((box.x1 + box.x2) / 2.0) / safe_w
            cy = ((box.y1 + box.y2) / 2.0) / safe_h
            bw = abs(box.x2 - box.x1) / safe_w
            bh = abs(box.y2 - box.y1) / safe_h
            output = sam3_processor.add_geometric_prompt(
                box=[cx, cy, bw, bh],
                label=True,
                state=state,
            )
            if isinstance(output, dict):
                state = output

        for pt in points:
            if hasattr(sam3_processor, "add_point_prompt"):
                output = sam3_processor.add_point_prompt(
                    point=[pt.x / safe_w, pt.y / safe_h],
                    label=bool(pt.label),
                    state=state,
                )
            else:
                output = sam3_processor.add_geometric_prompt(
                    box=[pt.x / safe_w, pt.y / safe_h, 1.0 / safe_w, 1.0 / safe_h],
                    label=bool(pt.label),
                    state=state,
                )
            if isinstance(output, dict):
                state = output
    else:
        raise HTTPException(
            status_code=501,
            detail="Loaded SAM 3 processor does not expose geometric prompt API",
        )

    if not isinstance(output, dict):
        return None, None, None, cache_hit

    masks = output.get("masks")
    boxes = output.get("boxes")
    scores = output.get("scores")

    count = 0
    if masks is not None and len(masks) > 0:
        count = len(masks)
    elif boxes is not None and len(boxes) > 0:
        count = len(boxes)
    if count == 0:
        return None, None, None, cache_hit

    best_idx = 0
    best_score: float | None = None
    if scores is not None and len(scores) > 0:
        score_vals = [float(scores[i]) for i in range(min(len(scores), count))]
        best_idx = int(np.argmax(score_vals))
        best_score = round(score_vals[best_idx], 4)

    best_mask = masks[best_idx] if masks is not None and best_idx < len(masks) else None
    best_box = boxes[best_idx] if boxes is not None and best_idx < len(boxes) else None
    return best_mask, best_score, best_box, cache_hit


# -- main endpoints -----------------------------------------------------------
@app.post("/", response_model=PredictResponse)
@app.post("/predict", response_model=PredictResponse)
def predict(req: PredictRequest) -> PredictResponse:
    start = time.perf_counter()
    try:
        image = _download_image(req.image_url)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to download image: {exc}")

    allowed = set(req.constraints.allowed_tools) if req.constraints.allowed_tools else None
    max_per = req.constraints.max_results_per_label
    targets = _resolve_prompt_targets(req, allowed)
    if not targets:
        latency = int((time.perf_counter() - start) * 1000)
        return PredictResponse(model=MODEL_NAME, latency_ms=latency, results=[])

    box_threshold = (
        req.box_threshold if req.box_threshold is not None else req.constraints.box_threshold
    )
    text_threshold = (
        req.text_threshold if req.text_threshold is not None else req.constraints.text_threshold
    )
    thresholds = [t for t in (box_threshold, text_threshold) if t is not None]
    score_threshold = max(thresholds) if thresholds else None
    epsilon = _clamp_epsilon(
        req.epsilon if req.epsilon is not None else req.constraints.epsilon
    )

    # Encode the image once per request (reusing LRU cache across repeat calls on same image).
    inference_state, _ = _get_or_encode_image(image)
    results: list[ResultItem] = []

    for query_prompt, lbl in targets:
        results.extend(
            _detect_and_segment(
                inference_state,
                query_prompt,
                lbl,
                max_per,
                score_threshold=score_threshold,
                epsilon=epsilon,
            )
        )

    latency = int((time.perf_counter() - start) * 1000)
    return PredictResponse(model=MODEL_NAME, latency_ms=latency, results=results)


@app.post("/predict/interactive", response_model=InteractivePredictResponse)
def predict_interactive(req: InteractivePredictRequest) -> InteractivePredictResponse:
    start = time.perf_counter()
    if sam3_processor is None:
        raise HTTPException(
            status_code=501,
            detail="SAM 3 processor is not loaded",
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
    best_mask, best_score, best_box, cache_hit = _segment_interactive(
        image, req.points, req.box
    )

    results: list[ResultItem] = []
    label_val = req.label or ""
    if req.tool == "rectTool":
        rect = _mask_to_rect(best_mask) if best_mask is not None else None
        if rect is None and best_box is not None:
            rect = _bbox_to_rect(best_box)
        elif rect is None and req.box is not None:
            rect = _bbox_to_rect([req.box.x1, req.box.y1, req.box.x2, req.box.y2])
        if rect is not None:
            results.append(
                ResultItem(
                    toolName="rectTool",
                    label=label_val,
                    result=rect,
                    score=best_score,
                )
            )
    else:
        points = _mask_to_polygon(best_mask, epsilon=epsilon) if best_mask is not None else []
        if len(points) >= 3:
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=label_val,
                    result={"type": "line", "points": points},
                    score=best_score,
                )
            )
        elif best_box is not None:
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=label_val,
                    result=_bbox_to_polygon(best_box),
                    score=best_score,
                )
            )
        elif req.box is not None:
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=label_val,
                    result=_bbox_to_polygon([req.box.x1, req.box.y1, req.box.x2, req.box.y2]),
                    score=best_score,
                )
            )

    latency = int((time.perf_counter() - start) * 1000)
    return InteractivePredictResponse(
        model=MODEL_NAME,
        latency_ms=latency,
        results=results,
        cache_hit=cache_hit,
    )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "model": MODEL_NAME,
        "device": device,
        "embedding_cache_size": len(EMBEDDING_CACHE),
    }


# -- entrypoint ---------------------------------------------------------------
def main():
    global sam3_model, sam3_processor, device, MODEL_NAME

    parser = argparse.ArgumentParser(description="LabelU SAM 3 Model Server")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument("--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()

    device = args.device

    from sam3.model_builder import build_sam3_image_model
    from sam3.model.sam3_image_processor import Sam3Processor

    logger.info("Loading SAM 3 on %s ...", device)
    sam3_model = build_sam3_image_model()
    if hasattr(sam3_model, "to"):
        sam3_model = sam3_model.to(device)
    if hasattr(sam3_model, "eval"):
        sam3_model.eval()
    sam3_processor = Sam3Processor(sam3_model)
    MODEL_NAME = "sam3"
    logger.info("SAM 3 loaded.")

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
