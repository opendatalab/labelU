"""Lightweight mock AI auto-label model server for ephemeral LabelU PR previews.

Implements LabelU's `/health` and `/predict` HTTP contract using only the Python
standard library so PR previews on Render Free tier can demonstrate single-sample
and batch AI Auto-Label end-to-end with zero GPU dependencies.

Strictly opt-in via `docker/preview-entrypoint.sh` (`PREVIEW_MOCK_AI=true` when
no external `AI_MODEL_ENDPOINT` / `AI_MODEL_URL` is configured).
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
import hashlib
import json
import math
import os
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse


MOCK_MODEL_NAME = "labelu-preview-mock-v1"
_INTERACTIVE_CACHE_LOCK = threading.Lock()
_INTERACTIVE_IMAGE_CACHE: OrderedDict[str, bool] = OrderedDict()
_INTERACTIVE_CACHE_MAXSIZE = 8

# Scene-aligned geometry presets for the 800x500 procedural preview demo images.
_SCENE_PRESETS: dict[str, dict[str, list[dict[str, Any]]]] = {
    "street_scene_01.png": {
        "rectTool": [
            {"x": 96, "y": 248, "width": 176, "height": 96, "score": 0.96},
            {"x": 454, "y": 196, "width": 208, "height": 140, "score": 0.93},
            {"x": 318, "y": 262, "width": 44, "height": 108, "score": 0.91},
        ],
        "polygonTool": [
            {
                "type": "line",
                "points": [
                    {"x": 58, "y": 362},
                    {"x": 742, "y": 362},
                    {"x": 786, "y": 484},
                    {"x": 14, "y": 484},
                ],
                "score": 0.92,
            }
        ],
        "lineTool": [
            {
                "type": "line",
                "points": [
                    {"x": 400, "y": 356},
                    {"x": 400, "y": 420},
                    {"x": 400, "y": 486},
                ],
                "score": 0.90,
            }
        ],
        "pointTool": [
            {"x": 698, "y": 168, "score": 0.89},
        ],
    },
    "highway_lanes_02.png": {
        "rectTool": [
            {"x": 172, "y": 276, "width": 146, "height": 84, "score": 0.95},
            {"x": 484, "y": 258, "width": 164, "height": 92, "score": 0.92},
        ],
        "polygonTool": [
            {
                "type": "line",
                "points": [
                    {"x": 270, "y": 210},
                    {"x": 530, "y": 210},
                    {"x": 770, "y": 488},
                    {"x": 30, "y": 488},
                ],
                "score": 0.91,
            }
        ],
        "lineTool": [
            {
                "type": "line",
                "points": [
                    {"x": 365, "y": 215},
                    {"x": 295, "y": 345},
                    {"x": 220, "y": 488},
                ],
                "score": 0.94,
            },
            {
                "type": "line",
                "points": [
                    {"x": 435, "y": 215},
                    {"x": 505, "y": 345},
                    {"x": 580, "y": 488},
                ],
                "score": 0.93,
            },
        ],
        "pointTool": [
            {"x": 400, "y": 120, "score": 0.88},
        ],
    },
    "crosswalk_preann_03.png": {
        "rectTool": [
            {"x": 130, "y": 236, "width": 166, "height": 94, "score": 0.95},
            {"x": 468, "y": 250, "width": 52, "height": 116, "score": 0.93},
        ],
        "polygonTool": [
            {
                "type": "line",
                "points": [
                    {"x": 96, "y": 374},
                    {"x": 704, "y": 374},
                    {"x": 744, "y": 456},
                    {"x": 56, "y": 456},
                ],
                "score": 0.92,
            }
        ],
        "lineTool": [
            {
                "type": "line",
                "points": [
                    {"x": 74, "y": 368},
                    {"x": 726, "y": 368},
                ],
                "score": 0.91,
            }
        ],
        "pointTool": [
            {"x": 664, "y": 152, "score": 0.90},
        ],
    },
    "warehouse_forklift_04.png": {
        "rectTool": [
            {"x": 274, "y": 244, "width": 196, "height": 138, "score": 0.96},
            {"x": 532, "y": 274, "width": 148, "height": 108, "score": 0.91},
        ],
        "polygonTool": [
            {
                "type": "line",
                "points": [
                    {"x": 170, "y": 368},
                    {"x": 630, "y": 368},
                    {"x": 748, "y": 484},
                    {"x": 52, "y": 484},
                ],
                "score": 0.90,
            }
        ],
        "lineTool": [
            {
                "type": "line",
                "points": [
                    {"x": 210, "y": 368},
                    {"x": 122, "y": 484},
                ],
                "score": 0.89,
            }
        ],
        "pointTool": [
            {"x": 370, "y": 266, "score": 0.92},
        ],
    },
    "parking_night_05.png": {
        "rectTool": [
            {"x": 92, "y": 272, "width": 172, "height": 96, "score": 0.94},
            {"x": 334, "y": 268, "width": 168, "height": 94, "score": 0.92},
            {"x": 584, "y": 276, "width": 48, "height": 104, "score": 0.89},
        ],
        "polygonTool": [
            {
                "type": "line",
                "points": [
                    {"x": 44, "y": 360},
                    {"x": 756, "y": 360},
                    {"x": 780, "y": 484},
                    {"x": 20, "y": 484},
                ],
                "score": 0.90,
            }
        ],
        "lineTool": [
            {
                "type": "line",
                "points": [
                    {"x": 298, "y": 366},
                    {"x": 280, "y": 476},
                ],
                "score": 0.88,
            }
        ],
        "pointTool": [
            {"x": 206, "y": 126, "score": 0.91},
            {"x": 604, "y": 126, "score": 0.90},
        ],
    },
}


def _extract_filename(image_url: str) -> str:
    if not image_url:
        return ""
    parsed = urlparse(image_url)
    path = parsed.path or image_url
    return os.path.basename(path.rstrip("/"))


def _fallback_geometry(tool_name: str, seed_int: int, index: int) -> dict[str, Any]:
    """Generate deterministic valid geometry within an 800x500 canvas."""
    x_offset = ((seed_int + index * 137) % 340) + 70
    y_offset = ((seed_int // 7 + index * 73) % 150) + 120

    if tool_name == "rectTool":
        return {"x": x_offset, "y": y_offset, "width": 170, "height": 110}
    if tool_name == "polygonTool":
        return {
            "type": "line",
            "points": [
                {"x": x_offset, "y": y_offset},
                {"x": x_offset + 180, "y": y_offset + 16},
                {"x": x_offset + 160, "y": y_offset + 130},
                {"x": x_offset - 16, "y": y_offset + 114},
            ],
        }
    if tool_name == "lineTool":
        return {
            "type": "line",
            "points": [
                {"x": x_offset, "y": y_offset},
                {"x": min(760, x_offset + 210), "y": min(470, y_offset + 65)},
            ],
        }
    if tool_name == "pointTool":
        return {"x": x_offset + 60, "y": y_offset + 45}
    return {}


def build_mock_predictions(payload: dict[str, Any]) -> dict[str, Any]:
    """Build valid LabelU auto-label predictions matching the requested task labels."""
    start = time.perf_counter()
    image_url = str(payload.get("image_url") or "")
    filename = _extract_filename(image_url)
    seed_int = int(hashlib.sha256((filename or image_url or "preview").encode("utf-8")).hexdigest()[:8], 16)

    constraints = payload.get("constraints") or {}
    allowed_tools = set(constraints.get("allowed_tools") or ["rectTool", "polygonTool", "pointTool", "lineTool"])
    max_per_label = max(1, int(constraints.get("max_results_per_label") or 100))

    raw_box_t = payload.get("box_threshold", constraints.get("box_threshold"))
    raw_text_t = payload.get("text_threshold", constraints.get("text_threshold"))
    thresholds = [float(t) for t in (raw_box_t, raw_text_t) if isinstance(t, (int, float)) and not isinstance(t, bool)]
    score_threshold = max(thresholds) if thresholds else None

    labels_by_tool: dict[str, list[str]] = {}
    for item in payload.get("labels") or []:
        tool = item.get("tool")
        name = item.get("name")
        if not tool or not name or tool not in allowed_tools:
            continue
        labels_by_tool.setdefault(tool, [])
        if name not in labels_by_tool[tool]:
            labels_by_tool[tool].append(name)

    preset = _SCENE_PRESETS.get(filename)
    results: list[dict[str, Any]] = []

    for tool_name, tool_labels in labels_by_tool.items():
        if not tool_labels:
            continue

        preset_items = (preset or {}).get(tool_name)
        if preset_items:
            per_label_counts: dict[str, int] = {}
            for idx, geo in enumerate(preset_items):
                score = float(geo.get("score", 0.90))
                if score_threshold is not None and score < score_threshold:
                    continue
                label_name = tool_labels[idx % len(tool_labels)]
                if per_label_counts.get(label_name, 0) >= max_per_label:
                    continue
                per_label_counts[label_name] = per_label_counts.get(label_name, 0) + 1
                result_geo = {k: v for k, v in geo.items() if k != "score"}
                results.append(
                    {
                        "toolName": tool_name,
                        "label": label_name,
                        "score": score,
                        "result": result_geo,
                    }
                )
        else:
            for idx, label_name in enumerate(tool_labels[:2]):
                score = round(0.92 - idx * 0.04, 2)
                if score_threshold is not None and score < score_threshold:
                    continue
                results.append(
                    {
                        "toolName": tool_name,
                        "label": label_name,
                        "score": score,
                        "result": _fallback_geometry(tool_name, seed_int, idx),
                    }
                )

    latency_ms = max(1, int((time.perf_counter() - start) * 1000))
    return {
        "model": MOCK_MODEL_NAME,
        "latency_ms": latency_ms,
        "warning_message": None,
        "results": results,
    }


def _record_interactive_cache(image_url: str) -> bool:
    key = hashlib.sha256((image_url or "preview").encode("utf-8")).hexdigest()
    with _INTERACTIVE_CACHE_LOCK:
        hit = key in _INTERACTIVE_IMAGE_CACHE
        _INTERACTIVE_IMAGE_CACHE[key] = True
        _INTERACTIVE_IMAGE_CACHE.move_to_end(key)
        while len(_INTERACTIVE_IMAGE_CACHE) > _INTERACTIVE_CACHE_MAXSIZE:
            _INTERACTIVE_IMAGE_CACHE.popitem(last=False)
        return hit


def _point_in_rect(px: float, py: float, rect: dict[str, Any]) -> bool:
    x = float(rect["x"])
    y = float(rect["y"])
    return x <= px <= x + float(rect["width"]) and y <= py <= y + float(rect["height"])


def _contour_around_box(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    epsilon: float,
    neg_points: list[tuple[float, float]],
) -> list[dict[str, float]]:
    """Build a deterministic polygon contour inside/around [x1, y1, x2, y2], adjusted by epsilon and negative clicks."""
    cx = (x1 + x2) / 2.0
    cy = (y1 + y2) / 2.0
    rx = max(8.0, (x2 - x1) / 2.0)
    ry = max(8.0, (y2 - y1) / 2.0)

    # Higher epsilon -> fewer vertices (4..12)
    eps = max(0.0, min(0.05, float(epsilon)))
    if eps >= 0.035:
        n_verts = 4
    elif eps >= 0.015:
        n_verts = 6
    elif eps >= 0.005:
        n_verts = 8
    else:
        n_verts = 12

    points: list[dict[str, float]] = []
    for i in range(n_verts):
        angle = (2.0 * math.pi * i) / n_verts
        vx = cx + rx * math.cos(angle)
        vy = cy + ry * math.sin(angle)
        # Pull vertex slightly away from nearby negative clicks so refinements visibly adjust shape
        for nx, ny in neg_points:
            dist = math.hypot(vx - nx, vy - ny)
            if dist < max(rx, ry) * 0.9:
                vx = vx + (cx - vx) * 0.35
                vy = vy + (cy - vy) * 0.35
        points.append({"x": round(max(0.0, vx), 2), "y": round(max(0.0, vy), 2)})
    return points


def build_mock_interactive_predictions(payload: dict[str, Any]) -> dict[str, Any]:
    """Build realistic interactive SAM click/box segmentation predictions for Render previews."""
    start = time.perf_counter()
    image_url = str(payload.get("image_url") or "")
    filename = _extract_filename(image_url)
    raw_points = payload.get("points") or []
    raw_box = payload.get("box")
    tool = payload.get("tool") or "polygonTool"
    if tool not in ("polygonTool", "rectTool"):
        tool = "polygonTool"
    label = payload.get("label") or ""
    raw_eps = payload.get("epsilon", 0.005)
    epsilon = max(0.0, min(0.05, float(raw_eps))) if isinstance(raw_eps, (int, float)) else 0.005

    if not raw_points and raw_box is None:
        raise ValueError("At least one point or a bounding box must be provided")

    cache_hit = _record_interactive_cache(image_url)
    pos_points = [
        (float(p["x"]), float(p["y"]))
        for p in raw_points
        if isinstance(p, dict) and "x" in p and "y" in p and int(p.get("label", 1)) == 1
    ]
    neg_points = [
        (float(p["x"]), float(p["y"]))
        for p in raw_points
        if isinstance(p, dict) and "x" in p and "y" in p and int(p.get("label", 1)) == 0
    ]
    anchor_points = pos_points or neg_points

    x1 = y1 = x2 = y2 = 0.0
    matched_preset_poly: list[dict[str, float]] | None = None
    score = 0.94

    if isinstance(raw_box, dict) and all(k in raw_box for k in ("x1", "y1", "x2", "y2")):
        bx1, bx2 = sorted((float(raw_box["x1"]), float(raw_box["x2"])))
        by1, by2 = sorted((float(raw_box["y1"]), float(raw_box["y2"])))
        x1, y1 = bx1, by1
        x2, y2 = max(bx1 + 8.0, bx2), max(by1 + 8.0, by2)
        score = 0.96
    elif anchor_points:
        # Snap to a known scene preset object if the first positive click lands inside one
        preset = _SCENE_PRESETS.get(filename) or {}
        ax, ay = anchor_points[0]
        snapped = False
        for rect in preset.get("rectTool", []):
            if _point_in_rect(ax, ay, rect):
                x1 = float(rect["x"])
                y1 = float(rect["y"])
                x2 = x1 + float(rect["width"])
                y2 = y1 + float(rect["height"])
                score = float(rect.get("score", 0.95))
                snapped = True
                break
        if not snapped:
            xs = [p[0] for p in anchor_points]
            ys = [p[1] for p in anchor_points]
            pad_x = max(36.0, (max(xs) - min(xs)) * 0.35)
            pad_y = max(30.0, (max(ys) - min(ys)) * 0.35)
            x1 = max(0.0, min(xs) - pad_x)
            y1 = max(0.0, min(ys) - pad_y)
            x2 = max(xs) + pad_x
            y2 = max(ys) + pad_y
            score = 0.93 if not neg_points else 0.96

    if tool == "rectTool":
        result_geo: dict[str, Any] = {
            "x": round(x1, 2),
            "y": round(y1, 2),
            "width": round(max(1.0, x2 - x1), 2),
            "height": round(max(1.0, y2 - y1), 2),
        }
    else:
        poly_points = matched_preset_poly or _contour_around_box(
            x1, y1, x2, y2, epsilon=epsilon, neg_points=neg_points
        )
        result_geo = {"type": "line", "points": poly_points}

    latency_ms = max(1, int((time.perf_counter() - start) * 1000))
    return {
        "model": MOCK_MODEL_NAME,
        "latency_ms": latency_ms,
        "cache_hit": cache_hit,
        "warning_message": None,
        "results": [
            {
                "toolName": tool,
                "label": label,
                "score": round(score, 4),
                "result": result_geo,
            }
        ],
    }


class MockModelHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, status_code: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if urlparse(self.path).path == "/health":
            self._send_json(
                HTTPStatus.OK,
                {"status": "ok", "model": MOCK_MODEL_NAME, "mock": True},
            )
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"detail": "Not Found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path.rstrip("/") or "/"
        if path not in ("/", "/predict", "/predict/interactive"):
            self._send_json(HTTPStatus.NOT_FOUND, {"detail": "Not Found"})
            return

        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(content_length) if content_length > 0 else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Payload must be a JSON object")
        except Exception as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"detail": f"Invalid JSON payload: {exc}"})
            return

        if path == "/predict/interactive":
            try:
                self._send_json(HTTPStatus.OK, build_mock_interactive_predictions(payload))
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"detail": str(exc)})
            return

        self._send_json(HTTPStatus.OK, build_mock_predictions(payload))


def create_server(host: str = "127.0.0.1", port: int = 8009) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), MockModelHandler)


def main() -> int:
    parser = argparse.ArgumentParser(description="LabelU preview mock AI model server")
    parser.add_argument("--host", default=os.environ.get("MOCK_MODEL_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("MOCK_MODEL_PORT", "8009")))
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    print(f"Mock AI model server listening on http://{args.host}:{args.port} ({MOCK_MODEL_NAME})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
