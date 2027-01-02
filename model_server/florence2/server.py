"""
LabelU Model Server — Florence-2

Lightweight reference implementation using Microsoft Florence-2 for
open-vocabulary image detection and segmentation.

Implements the LabelU auto-label model API protocol:
  POST / or /predict  →  { request_id, image_url, labels, constraints, prompt }
  Returns             →  { model, results: [{ toolName, label, result, score }], ... }

Quick start:
  pip install -r requirements.txt
  python server.py                        # default: 0.0.0.0:5000
  python server.py --port 5001 --device cuda
"""

from __future__ import annotations

import argparse
import io
import logging
import math
import time
from typing import Any

import httpx
import numpy as np
import torch
import uvicorn
from fastapi import FastAPI, HTTPException
from PIL import Image
from pydantic import BaseModel, Field
from transformers import AutoModelForCausalLM, AutoProcessor

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("florence2-server")

app = FastAPI(title="LabelU Florence-2 Model Server")

# ── globals (set in main) ─────────────────────────────────────────────
model = None
processor = None
device = "cpu"

MODEL_NAME = "microsoft/Florence-2-base"
DEFAULT_EPSILON = 0.005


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


# ── helpers ───────────────────────────────────────────────────────────
def _clamp_epsilon(epsilon: float | None, default: float = DEFAULT_EPSILON) -> float:
    if epsilon is None or isinstance(epsilon, bool) or not math.isfinite(epsilon):
        return default
    return max(0.0, min(0.05, float(epsilon)))


def _download_image(url: str) -> Image.Image:
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
    return Image.open(io.BytesIO(resp.content)).convert("RGB")


def _run_florence(image: Image.Image, task_prompt: str, text_input: str = "") -> dict:
    full_prompt = task_prompt if not text_input else task_prompt + text_input
    inputs = processor(text=full_prompt, images=image, return_tensors="pt").to(device)
    with torch.inference_mode():
        generated_ids = model.generate(
            **inputs,
            max_new_tokens=1024,
            num_beams=3,
        )
    generated_text = processor.batch_decode(generated_ids, skip_special_tokens=False)[0]
    return processor.post_process_generation(
        generated_text, task=task_prompt, image_size=image.size
    )


def _bbox_to_rect(bbox: list[float]) -> dict[str, float]:
    """Convert [x1, y1, x2, y2] to {x, y, width, height}."""
    x1, y1, x2, y2 = (float(v) for v in bbox)
    return {"x": x1, "y": y1, "width": x2 - x1, "height": y2 - y1}


def _bbox_to_point(bbox: list[float]) -> dict[str, float]:
    """Convert [x1, y1, x2, y2] to center point {x, y}."""
    x1, y1, x2, y2 = (float(v) for v in bbox)
    return {"x": (x1 + x2) / 2.0, "y": (y1 + y2) / 2.0}


def _bbox_to_polygon(bbox: list[float]) -> dict[str, Any]:
    """Convert [x1, y1, x2, y2] to a valid 4-corner polygon fallback."""
    x1, y1, x2, y2 = (float(v) for v in bbox)
    return {
        "type": "line",
        "points": [
            {"x": x1, "y": y1},
            {"x": x2, "y": y1},
            {"x": x2, "y": y2},
            {"x": x1, "y": y2},
        ],
    }


def _rect_to_polygon(rect: dict[str, float]) -> dict[str, Any]:
    """Convert {x, y, width, height} to a valid 4-corner polygon fallback."""
    x1 = float(rect["x"])
    y1 = float(rect["y"])
    x2 = x1 + float(rect["width"])
    y2 = y1 + float(rect["height"])
    return _bbox_to_polygon([x1, y1, x2, y2])


def _clamp_loc(val: float, size: int) -> int:
    """Normalize pixel coordinate to Florence-2's [0, 999] location token range."""
    if size <= 0:
        return 0
    return max(0, min(999, int(round(val / size * 999))))


def _coords_to_points(coords: list[Any]) -> list[dict[str, float]]:
    """Convert flat [x0, y0, x1, y1, ...] coordinate list safely (ignoring dangling odd tail)."""
    pair_end = len(coords) - (len(coords) % 2)
    return [
        {"x": float(coords[j]), "y": float(coords[j + 1])}
        for j in range(0, pair_end, 2)
    ]


def _point_line_distance(
    pt: dict[str, float], start: dict[str, float], end: dict[str, float]
) -> float:
    dx = end["x"] - start["x"]
    dy = end["y"] - start["y"]
    if dx == 0.0 and dy == 0.0:
        return math.hypot(pt["x"] - start["x"], pt["y"] - start["y"])
    return abs(dy * pt["x"] - dx * pt["y"] + end["x"] * start["y"] - end["y"] * start["x"]) / math.hypot(dx, dy)


def _rdp_recursive(points: list[dict[str, float]], tol: float) -> list[dict[str, float]]:
    if len(points) <= 2:
        return points
    max_dist = -1.0
    split_idx = 0
    start, end = points[0], points[-1]
    for i in range(1, len(points) - 1):
        d = _point_line_distance(points[i], start, end)
        if d > max_dist:
            max_dist = d
            split_idx = i
    if max_dist > tol:
        left = _rdp_recursive(points[: split_idx + 1], tol)
        right = _rdp_recursive(points[split_idx:], tol)
        return left[:-1] + right
    return [start, end]


def _simplify_polygon_points(
    points: list[dict[str, float]],
    epsilon: float | None,
) -> list[dict[str, float]]:
    """Simplify closed polygon vertices using Douglas-Peucker scaled by perimeter."""
    if epsilon is None or len(points) <= 3:
        return points
    eps_ratio = _clamp_epsilon(epsilon, default=0.0)
    if eps_ratio <= 0.0:
        return points
    perimeter = sum(
        math.hypot(
            points[(i + 1) % len(points)]["x"] - points[i]["x"],
            points[(i + 1) % len(points)]["y"] - points[i]["y"],
        )
        for i in range(len(points))
    )
    tol = eps_ratio * perimeter
    if tol <= 0.0:
        return points
    closed = points + [points[0]]
    simplified = _rdp_recursive(closed, tol)[:-1]
    return simplified if len(simplified) >= 3 else points


def _mask_to_polygon_points(
    mask: np.ndarray,
    epsilon: float = DEFAULT_EPSILON,
) -> list[dict[str, float]]:
    """Extract the largest contour from a binary mask as polygon points."""
    import cv2

    contours, _ = cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )
    if not contours:
        return []
    largest = max(contours, key=cv2.contourArea)
    eps = _clamp_epsilon(epsilon) * cv2.arcLength(largest, True)
    approx = cv2.approxPolyDP(largest, eps, True)
    return [{"x": float(pt[0][0]), "y": float(pt[0][1])} for pt in approx]


def _index_labels(labels: list[LabelItem]) -> dict[str, list[LabelItem]]:
    mapping: dict[str, list[LabelItem]] = {}
    for lbl in labels:
        key = lbl.name.strip().lower()
        if not key:
            continue
        entries = mapping.setdefault(key, [])
        if not any(existing.tool == lbl.tool and existing.name == lbl.name for existing in entries):
            entries.append(lbl)
    return mapping


def _format_box_result(tool: str, label: str, bbox: list[float]) -> ResultItem | None:
    if tool == "rectTool":
        return ResultItem(toolName="rectTool", label=label, result=_bbox_to_rect(bbox), score=None)
    if tool == "pointTool":
        return ResultItem(toolName="pointTool", label=label, result=_bbox_to_point(bbox), score=None)
    if tool == "polygonTool":
        return ResultItem(toolName="polygonTool", label=label, result=_bbox_to_polygon(bbox), score=None)
    # lineTool cannot be produced from bounding box detections
    return None


def _detect_raw_boxes(
    image: Image.Image,
    labels: list[LabelItem],
    prompt: str | None = None,
) -> list[tuple[list[float], str]]:
    """Return raw (bbox_xyxy, detected_label) tuples using prompt override or <OD> + phrase grounding."""
    if prompt and prompt.strip():
        raw = _run_florence(image, "<CAPTION_TO_PHRASE_GROUNDING>", prompt.strip())
        data = raw.get("<CAPTION_TO_PHRASE_GROUNDING>", {})
        return [
            (bbox, det_label.strip())
            for bbox, det_label in zip(data.get("bboxes", []), data.get("labels", []))
        ]

    # Step 1: Run <OD> baseline
    raw_od = _run_florence(image, "<OD>")
    od_data = raw_od.get("<OD>", {})
    od_boxes = [
        (bbox, det_label.strip())
        for bbox, det_label in zip(od_data.get("bboxes", []), od_data.get("labels", []))
    ]
    od_labels_found = {lbl.lower() for _, lbl in od_boxes}
    logger.info("<OD> found %d objects: %s", len(od_boxes), od_labels_found)

    # Step 2: Run phrase grounding for supported configured labels not covered by <OD>
    uncovered = list(dict.fromkeys(
        lbl.name for lbl in labels
        if lbl.tool in ("rectTool", "pointTool", "polygonTool")
        and lbl.name.strip()
        and lbl.name.strip().lower() not in od_labels_found
    ))
    grounding_boxes: list[tuple[list[float], str]] = []
    if uncovered:
        caption = ". ".join(uncovered)
        raw_g = _run_florence(image, "<CAPTION_TO_PHRASE_GROUNDING>", caption)
        logger.info("<CAPTION_TO_PHRASE_GROUNDING> raw: %s", raw_g)
        g_data = raw_g.get("<CAPTION_TO_PHRASE_GROUNDING>", {})
        grounding_boxes = [
            (bbox, det_label.strip())
            for bbox, det_label in zip(g_data.get("bboxes", []), g_data.get("labels", []))
        ]

    return od_boxes + grounding_boxes


def _detect_matched_boxes(
    image: Image.Image,
    labels: list[LabelItem],
    max_per_label: int,
    filter_by_labels: bool = False,
    prompt: str | None = None,
    allowed: set[str] | None = None,
) -> list[tuple[str, str, list[float]]]:
    """Detect and match raw boxes to (tool, canonical_label, bbox_xyxy), enforcing max_per_label."""
    label_entries_by_norm = _index_labels(labels)
    supported_box_tools = ("rectTool", "pointTool", "polygonTool")
    default_tool = next(
        (
            lbl.tool for lbl in labels
            if lbl.tool in supported_box_tools and (allowed is None or lbl.tool in allowed)
        ),
        next(
            (t for t in supported_box_tools if allowed is None or t in allowed),
            "rectTool",
        ),
    )

    raw_boxes = _detect_raw_boxes(image, labels, prompt=prompt)

    matched_boxes: list[tuple[str, str, list[float]]] = []
    counts: dict[tuple[str, str], int] = {}

    for bbox, det_label in raw_boxes:
        norm = det_label.lower()
        matched_items = label_entries_by_norm.get(norm, [])

        if matched_items:
            targets = [(item.tool, item.name) for item in matched_items]
        elif filter_by_labels:
            continue
        else:
            targets = [(default_tool, det_label)]

        for tool, canonical_label in targets:
            if tool not in supported_box_tools:
                # lineTool cannot be produced from bounding box detections
                continue
            if allowed is not None and tool not in allowed:
                continue
            count_key = (tool, canonical_label)
            if counts.get(count_key, 0) >= max_per_label:
                continue
            counts[count_key] = counts.get(count_key, 0) + 1
            matched_boxes.append((tool, canonical_label, bbox))

    return matched_boxes


def _detect_with_grounding(
    image: Image.Image,
    labels: list[LabelItem],
    max_per_label: int,
    filter_by_labels: bool = False,
    prompt: str | None = None,
    allowed: set[str] | None = None,
) -> list[ResultItem]:
    """Detect objects, preserve configured label casing, skip invalid lineTool boxes, and enforce max_per_label."""
    matched = _detect_matched_boxes(
        image,
        labels,
        max_per_label,
        filter_by_labels=filter_by_labels,
        prompt=prompt,
        allowed=allowed,
    )
    results: list[ResultItem] = []
    for tool, canonical_label, bbox in matched:
        formatted = _format_box_result(tool, canonical_label, bbox)
        if formatted is not None:
            results.append(formatted)
    return results


def _segment_for_labels(
    image: Image.Image,
    labels: list[LabelItem],
    max_per_label: int,
    filter_by_labels: bool = False,
    prompt: str | None = None,
    epsilon: float | None = None,
) -> list[ResultItem]:
    """Detect all instances first, then segment each via <REGION_TO_SEGMENTATION>."""
    results: list[ResultItem] = []
    seg_labels = [lbl for lbl in labels if lbl.tool == "polygonTool"]
    if not seg_labels and not (prompt and prompt.strip() and not filter_by_labels):
        return results

    det_boxes = _detect_matched_boxes(
        image,
        seg_labels,
        max_per_label,
        filter_by_labels=filter_by_labels,
        prompt=prompt,
        allowed={"polygonTool"},
    )
    logger.info("Segment pipeline: detected %d bboxes for polygon labels", len(det_boxes))

    w, h = image.size
    counts: dict[str, int] = {}

    for _, canonical_label, bbox in det_boxes:
        if counts.get(canonical_label, 0) >= max_per_label:
            continue

        x1, y1, x2, y2 = (float(v) for v in bbox)
        loc_x1 = _clamp_loc(x1, w)
        loc_y1 = _clamp_loc(y1, h)
        loc_x2 = _clamp_loc(x2, w)
        loc_y2 = _clamp_loc(y2, h)
        region_text = f"<loc_{loc_x1}><loc_{loc_y1}><loc_{loc_x2}><loc_{loc_y2}>"

        polygon_emitted = False
        try:
            raw = _run_florence(image, "<REGION_TO_SEGMENTATION>", region_text)
            seg_data = raw.get("<REGION_TO_SEGMENTATION>", {})
            polygons_raw = seg_data.get("polygons", [])

            for polygon in polygons_raw[:1]:
                if isinstance(polygon, list) and len(polygon) > 0:
                    coords = polygon[0] if isinstance(polygon[0], list) else polygon
                    if not isinstance(coords, list):
                        continue
                    points = _coords_to_points(coords)
                    if len(points) >= 3:
                        points = _simplify_polygon_points(points, epsilon)
                        counts[canonical_label] = counts.get(canonical_label, 0) + 1
                        results.append(
                            ResultItem(
                                toolName="polygonTool",
                                label=canonical_label,
                                result={"type": "line", "points": points},
                                score=None,
                            )
                        )
                        polygon_emitted = True
        except Exception as exc:
            logger.warning("Region segmentation failed for bbox %s: %s", bbox, exc)

        if not polygon_emitted:
            counts[canonical_label] = counts.get(canonical_label, 0) + 1
            results.append(
                ResultItem(
                    toolName="polygonTool",
                    label=canonical_label,
                    result=_bbox_to_polygon(bbox),
                    score=None,
                )
            )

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
    max_per = req.constraints.max_results_per_label
    req_epsilon = req.epsilon if req.epsilon is not None else req.constraints.epsilon
    results: list[ResultItem] = []

    need_detect = allowed is None or bool(allowed & {"rectTool", "pointTool"})
    need_segment = allowed is None or "polygonTool" in allowed

    if need_detect:
        detect_allowed = {"rectTool", "pointTool"} if allowed is None else (allowed & {"rectTool", "pointTool"})
        detect_labels = [
            lbl for lbl in req.labels
            if lbl.tool in ("rectTool", "pointTool", "lineTool")
            and (allowed is None or lbl.tool in allowed)
        ]
        has_box_labels = any(lbl.tool in detect_allowed for lbl in detect_labels)

        logger.info("detect_labels: %s", detect_labels)

        if has_box_labels or (req.prompt and req.prompt.strip() and not req.constraints.filter_by_labels):
            results.extend(
                _detect_with_grounding(
                    image,
                    detect_labels,
                    max_per,
                    req.constraints.filter_by_labels,
                    prompt=req.prompt,
                    allowed=detect_allowed,
                )
            )

    if need_segment:
        seg_labels = [lbl for lbl in req.labels if lbl.tool == "polygonTool"]
        if seg_labels or (
            not need_detect
            and req.prompt
            and req.prompt.strip()
            and not req.constraints.filter_by_labels
        ):
            results.extend(
                _segment_for_labels(
                    image,
                    seg_labels,
                    max_per,
                    req.constraints.filter_by_labels,
                    prompt=req.prompt,
                    epsilon=req_epsilon,
                )
            )

    latency = int((time.perf_counter() - start) * 1000)
    return PredictResponse(model=MODEL_NAME, latency_ms=latency, results=results)


@app.post("/predict/interactive")
def predict_interactive():
    raise HTTPException(
        status_code=501,
        detail="Florence-2 does not support interactive click/box segmentation; use SAM 3 or GroundingDINO+SAM",
    )


@app.get("/health")
async def health():
    return {"status": "ok", "model": MODEL_NAME, "device": device}


# ── entrypoint ────────────────────────────────────────────────────────
def main():
    global model, processor, device, MODEL_NAME

    parser = argparse.ArgumentParser(description="LabelU Florence-2 Model Server")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--host", type=str, default="0.0.0.0")
    parser.add_argument(
        "--device", type=str, default="cuda" if torch.cuda.is_available() else "cpu"
    )
    parser.add_argument("--model", type=str, default=MODEL_NAME)
    args = parser.parse_args()

    device = args.device
    MODEL_NAME = args.model

    logger.info("Loading %s on %s ...", MODEL_NAME, device)
    processor = AutoProcessor.from_pretrained(MODEL_NAME, trust_remote_code=True)
    model = (
        AutoModelForCausalLM.from_pretrained(
            MODEL_NAME,
            trust_remote_code=True,
            torch_dtype=torch.float16 if "cuda" in device else torch.float32,
        )
        .to(device)
        .eval()
    )
    logger.info("Model loaded.")

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
