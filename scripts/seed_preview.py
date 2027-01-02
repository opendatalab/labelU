"""Idempotent preview data seeder for ephemeral LabelU PR preview environments.

Creates a default demo account and ready-to-annotate Image, Audio & Video tasks
using LabelU's own FastAPI app in-process (httpx ASGITransport), so all password
hashes, thumbnails, storage paths, pre-annotations, and DB rows follow the exact
PR schema.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx
from PIL import Image, ImageDraw

DEMO_USERNAME = os.environ.get("PREVIEW_DEMO_USER", "demo@example.com")
DEMO_PASSWORD = os.environ.get("PREVIEW_DEMO_PASSWORD", "Demo123456")


# ── Procedural Image Scene Generators (800x500) ───────────────────────────────


def _draw_header(draw: ImageDraw.ImageDraw, title: str, subtitle: str = "") -> None:
    draw.rectangle([0, 0, 800, 42], fill=(20, 28, 42))
    label = f"LabelU Preview | {title}" + (f" - {subtitle}" if subtitle else "")
    draw.text((16, 14), label, fill=(240, 244, 248))


def _draw_car(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    w: int,
    h: int,
    body_rgb: tuple[int, int, int],
) -> None:
    cabin_y = y + int(h * 0.08)
    body_y = y + int(h * 0.42)
    wheel_r = max(10, int(h * 0.16))
    draw.polygon(
        [
            (x + int(w * 0.18), body_y),
            (x + int(w * 0.30), cabin_y),
            (x + int(w * 0.72), cabin_y),
            (x + int(w * 0.84), body_y),
        ],
        fill=body_rgb,
        outline=(24, 28, 36),
    )
    draw.polygon(
        [
            (x + int(w * 0.24), body_y - 3),
            (x + int(w * 0.33), cabin_y + 6),
            (x + int(w * 0.68), cabin_y + 6),
            (x + int(w * 0.77), body_y - 3),
        ],
        fill=(195, 224, 246),
    )
    draw.rounded_rectangle(
        [x, body_y, x + w, y + h - wheel_r],
        radius=10,
        fill=body_rgb,
        outline=(24, 28, 36),
        width=3,
    )
    for cx in (x + int(w * 0.24), x + int(w * 0.76)):
        cy = y + h - wheel_r
        draw.ellipse([cx - wheel_r, cy - wheel_r, cx + wheel_r, cy + wheel_r], fill=(35, 38, 44))
        hub_r = max(4, wheel_r // 2)
        draw.ellipse([cx - hub_r, cy - hub_r, cx + hub_r, cy + hub_r], fill=(175, 182, 192))


def _draw_pedestrian(draw: ImageDraw.ImageDraw, x: int, y: int, w: int, h: int) -> None:
    cx = x + w // 2
    head_r = max(7, w // 4)
    draw.ellipse([cx - head_r, y + 4, cx + head_r, y + 4 + head_r * 2], fill=(244, 206, 174), outline=(30, 30, 30))
    torso_top = y + 4 + head_r * 2 + 2
    torso_bot = y + int(h * 0.64)
    draw.rounded_rectangle(
        [cx - w // 3, torso_top, cx + w // 3, torso_bot],
        radius=6,
        fill=(235, 87, 87),
        outline=(30, 30, 30),
        width=2,
    )
    draw.line([(cx - 6, torso_bot), (cx - 10, y + h - 4)], fill=(45, 58, 82), width=6)
    draw.line([(cx + 6, torso_bot), (cx + 10, y + h - 4)], fill=(45, 58, 82), width=6)


def make_demo_png(scene: str, filename: str) -> bytes:
    """Generate distinct 800x500 procedural scenes tailored to multi-tool image annotation."""
    img = Image.new("RGB", (800, 500), (226, 236, 248))
    draw = ImageDraw.Draw(img)

    if scene == "street":
        # Sky + urban skyline + road + sedan + bus + pedestrian + traffic light
        draw.rectangle([0, 42, 800, 260], fill=(198, 224, 248))
        buildings = [(20, 110, 150, 260, (164, 178, 198)), (170, 82, 310, 260, (148, 164, 186)), (340, 128, 490, 260, (172, 184, 202)), (520, 92, 770, 260, (142, 158, 182))]
        for x1, y1, x2, y2, col in buildings:
            draw.rectangle([x1, y1, x2, y2], fill=col, outline=(100, 114, 134), width=2)
            for wx in range(x1 + 14, x2 - 18, 28):
                for wy in range(y1 + 18, y2 - 20, 28):
                    draw.rectangle([wx, wy, wx + 14, wy + 16], fill=(228, 240, 252))
        # Sidewalk & asphalt
        draw.rectangle([0, 260, 800, 354], fill=(196, 198, 202))
        draw.polygon([(58, 362), (742, 362), (786, 484), (14, 484)], fill=(78, 84, 96))
        draw.rectangle([0, 354, 800, 500], fill=(72, 78, 88))
        # Center dashed lane line
        for ly in range(364, 486, 28):
            draw.line([(400, ly), (400, min(488, ly + 16))], fill=(250, 208, 60), width=5)
        # Sedan, bus, pedestrian
        _draw_car(draw, 96, 248, 176, 96, (47, 128, 237))
        draw.rounded_rectangle([454, 196, 662, 326], radius=10, fill=(242, 153, 74), outline=(30, 34, 42), width=3)
        for wx in range(472, 620, 42):
            draw.rectangle([wx, 214, wx + 30, 258], fill=(208, 232, 248), outline=(50, 60, 74))
        for cx in (500, 614):
            draw.ellipse([cx - 16, 314, cx + 16, 346], fill=(35, 38, 44))
        _draw_pedestrian(draw, 318, 262, 44, 108)
        # Traffic signal landmark
        draw.line([(698, 168), (698, 350)], fill=(64, 70, 80), width=6)
        draw.rounded_rectangle([684, 134, 712, 204], radius=4, fill=(36, 40, 48))
        draw.ellipse([691, 142, 705, 156], fill=(235, 87, 87))
        draw.ellipse([691, 162, 705, 176], fill=(242, 201, 76))
        draw.ellipse([691, 182, 705, 196], fill=(39, 174, 96))
        _draw_header(draw, filename, "Urban Street (Rect / Polygon / Line / Point)")

    elif scene == "highway":
        # Open sky + mountains + multi-lane perspective highway + gantry
        draw.rectangle([0, 42, 800, 210], fill=(176, 214, 246))
        draw.polygon([(0, 210), (140, 126), (290, 210)], fill=(134, 166, 152))
        draw.polygon([(210, 210), (420, 118), (640, 210)], fill=(118, 152, 142))
        draw.polygon([(520, 210), (690, 132), (800, 210)], fill=(138, 168, 156))
        draw.rectangle([0, 210, 800, 500], fill=(122, 166, 106))
        draw.polygon([(270, 210), (530, 210), (770, 488), (30, 488)], fill=(76, 82, 92))
        # Perspective lane markings
        draw.line([(365, 215), (220, 488)], fill=(252, 252, 252), width=5)
        draw.line([(435, 215), (580, 488)], fill=(252, 252, 252), width=5)
        draw.line([(400, 215), (400, 488)], fill=(250, 204, 52), width=4)
        # Overhead highway gantry sign
        draw.line([(160, 130), (160, 290)], fill=(96, 104, 116), width=8)
        draw.line([(640, 130), (640, 290)], fill=(96, 104, 116), width=8)
        draw.line([(160, 136), (640, 136)], fill=(96, 104, 116), width=8)
        draw.rectangle([310, 96, 490, 154], fill=(24, 138, 84), outline=(245, 245, 245), width=3)
        draw.text((336, 118), "EXIT 12  ->  NORTH", fill=(255, 255, 255))
        _draw_car(draw, 172, 276, 146, 84, (235, 87, 87))
        _draw_car(draw, 484, 258, 164, 92, (45, 156, 219))
        _draw_header(draw, filename, "Highway Lanes (Skipped Sample Demo)")

    elif scene == "crosswalk":
        # Intersection with crisp zebra crosswalk, car, pedestrian, signal landmark
        draw.rectangle([0, 42, 800, 240], fill=(214, 232, 248))
        draw.rectangle([40, 110, 280, 240], fill=(180, 188, 200), outline=(120, 128, 140), width=2)
        draw.rectangle([500, 96, 760, 240], fill=(168, 178, 194), outline=(112, 120, 134), width=2)
        draw.rectangle([0, 240, 800, 350], fill=(198, 202, 206))
        draw.rectangle([0, 350, 800, 500], fill=(74, 80, 90))
        # Stop line + zebra crosswalk stripes
        draw.line([(74, 368), (726, 368)], fill=(250, 250, 250), width=6)
        for sx in range(96, 680, 62):
            draw.polygon([(sx, 378), (sx + 38, 378), (sx + 28, 452), (sx - 10, 452)], fill=(242, 244, 248))
        _draw_car(draw, 130, 236, 166, 94, (39, 174, 96))
        _draw_pedestrian(draw, 468, 250, 52, 116)
        draw.line([(664, 152), (664, 344)], fill=(64, 70, 80), width=6)
        draw.polygon([(644, 158), (664, 124), (684, 158)], fill=(242, 201, 76), outline=(40, 40, 40))
        _draw_header(draw, filename, "Crosswalk (Pre-Annotated via .jsonl)")

    elif scene == "warehouse":
        # Indoor logistics warehouse aisle with racks, crates, forklift, floor safety zone
        draw.rectangle([0, 42, 800, 368], fill=(226, 228, 232))
        draw.rectangle([0, 368, 800, 500], fill=(166, 172, 180))
        # Left & right storage racks
        for rx in (36, 650):
            draw.rectangle([rx, 92, rx + 112, 368], fill=(116, 126, 142), outline=(64, 70, 82), width=3)
            for sy in (148, 218, 290):
                draw.line([(rx, sy), (rx + 112, sy)], fill=(242, 153, 74), width=5)
                draw.rectangle([rx + 12, sy - 44, rx + 52, sy - 4], fill=(196, 154, 108), outline=(92, 68, 44), width=2)
                draw.rectangle([rx + 58, sy - 38, rx + 100, sy - 4], fill=(182, 138, 92), outline=(92, 68, 44), width=2)
        # Safety floor zone polygon & guide lines
        draw.polygon([(170, 368), (630, 368), (748, 484), (52, 484)], fill=(144, 152, 162), outline=(242, 201, 76), width=4)
        draw.line([(210, 368), (122, 484)], fill=(242, 201, 76), width=5)
        # Forklift & pallet crates
        draw.rounded_rectangle([274, 244, 434, 366], radius=8, fill=(242, 184, 36), outline=(36, 40, 48), width=3)
        draw.rectangle([296, 258, 378, 314], fill=(214, 226, 238), outline=(36, 40, 48), width=2)
        draw.line([(434, 248), (434, 374)], fill=(50, 56, 66), width=8)
        draw.line([(434, 364), (470, 364)], fill=(50, 56, 66), width=6)
        for cx in (306, 404):
            draw.ellipse([cx - 18, 350, cx + 18, 386], fill=(38, 42, 48))
        draw.rectangle([532, 274, 680, 382], fill=(198, 152, 102), outline=(92, 66, 40), width=3)
        draw.line([(532, 328), (680, 328)], fill=(116, 86, 54), width=2)
        _draw_header(draw, filename, "Warehouse Logistics (AI Auto-Label Ready)")

    else:  # parking_night
        # Nighttime parking lot with lampposts, parked cars, walkway
        draw.rectangle([0, 42, 800, 260], fill=(24, 34, 58))
        draw.rectangle([0, 260, 800, 500], fill=(48, 54, 66))
        # Glowing lampposts
        for lx in (206, 604):
            draw.line([(lx, 126), (lx, 272)], fill=(134, 142, 156), width=6)
            draw.ellipse([lx - 26, 108, lx + 26, 144], fill=(255, 240, 170))
        # Parking stall lines
        draw.polygon([(44, 360), (756, 360), (780, 484), (20, 484)], fill=(58, 64, 78), outline=(140, 150, 168), width=2)
        draw.line([(298, 366), (280, 476)], fill=(240, 244, 248), width=4)
        draw.line([(536, 366), (554, 476)], fill=(240, 244, 248), width=4)
        _draw_car(draw, 92, 272, 172, 96, (155, 81, 224))
        _draw_car(draw, 334, 268, 168, 94, (86, 204, 242))
        _draw_pedestrian(draw, 584, 276, 48, 104)
        _draw_header(draw, filename, "Night Parking Lot (AI Auto-Label Ready)")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ── Procedural Acoustic WAV Generators ────────────────────────────────────────


def make_demo_wav(
    duration_sec: int,
    style: str = "speech",
    base_freq: float = 220.0,
    sample_rate: int = 8000,
) -> bytes:
    """Synthesize distinct playable 16-bit mono WAV clips tailored to audio annotation."""
    n = duration_sec * sample_rate
    buf = bytearray(44 + n * 2)
    data_size = n * 2
    buf[0:4] = b"RIFF"
    struct.pack_into("<I", buf, 4, 36 + data_size)
    buf[8:12] = b"WAVE"
    buf[12:16] = b"fmt "
    struct.pack_into("<IHHIIHH", buf, 16, 16, 1, 1, sample_rate, sample_rate * 2, 2, 16)
    buf[36:40] = b"data"
    struct.pack_into("<I", buf, 40, data_size)

    chord_ratios = [1.0, 1.25, 1.5]
    notes = [1.0, 1.122, 1.26, 1.498, 1.682, 1.498, 1.26, 1.0]

    for i in range(n):
        t = i / sample_rate
        if style == "speech":
            # Speech-like syllabic bursts separated by clear pauses
            phrase_on = 1.0 if (int(t // 2.5) % 3 != 2) else 0.08
            syllable = 0.25 + 0.75 * abs(math.sin(math.pi * t * 3.2))
            pitch = base_freq * (1.0 + 0.14 * math.sin(2 * math.pi * t * 0.6))
            raw = (
                0.65 * math.sin(2 * math.pi * pitch * t)
                + 0.25 * math.sin(2 * math.pi * pitch * 2.0 * t)
                + 0.10 * math.sin(2 * math.pi * pitch * 3.0 * t)
            )
            val = int(raw * 15000 * phrase_on * syllable)
        elif style == "percussion":
            # Sharp percussive event spikes every 1.5s ideal for audioFrameTool
            beat_phase = t % 1.5
            spike = math.exp(-beat_phase * 14.0)
            freq = base_freq * (1.8 if int(t / 1.5) % 2 == 0 else 1.1)
            raw = math.sin(2 * math.pi * freq * t) + 0.45 * math.sin(2 * math.pi * (freq * 2.7) * t)
            ambient = 0.06 * math.sin(2 * math.pi * 110.0 * t)
            val = int((raw * spike * 0.85 + ambient) * 18000)
        elif style == "dialogue":
            # Alternating low/high speaker turns with short silence gaps
            turn = int(t // 3.0)
            turn_pos = t % 3.0
            active = 1.0 if turn_pos < 2.35 else 0.05
            speaker_freq = base_freq * (0.85 if turn % 2 == 0 else 1.32)
            cadence = 0.35 + 0.65 * abs(math.sin(math.pi * t * 2.8))
            raw = 0.7 * math.sin(2 * math.pi * speaker_freq * t) + 0.3 * math.sin(2 * math.pi * speaker_freq * 2.0 * t)
            val = int(raw * 14500 * active * cadence)
        else:  # ambient
            # Warm harmonic chord progression
            root = base_freq * notes[int(t / 2.0) % len(notes)]
            env = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(2 * math.pi * t / 4.0))
            raw = sum(math.sin(2 * math.pi * root * r * t) for r in chord_ratios) / len(chord_ratios)
            val = int(raw * 14000 * env)

        struct.pack_into("<h", buf, 44 + i * 2, max(-32767, min(32767, val)))
    return bytes(buf)


# ── Procedural H.264 MP4 Video Generator (640x360) ────────────────────────────


def make_demo_mp4(scene: str, filename: str, duration_sec: int = 8, fps: int = 10) -> bytes | None:
    """Synthesize a lightweight browser-playable H.264 MP4 clip using Pillow + ffmpeg."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        print(f"WARNING: ffmpeg not found; skipping video generation for {filename}.", file=sys.stderr, flush=True)
        return None

    width, height = 640, 360
    total_frames = duration_sec * fps

    with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tmp:
        out_path = Path(tmp.name)

    try:
        proc = subprocess.Popen(
            [
                ffmpeg_bin,
                "-y",
                "-loglevel",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{width}x{height}",
                "-r",
                str(fps),
                "-i",
                "pipe:0",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-crf",
                "28",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                str(out_path),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        assert proc.stdin is not None

        for frame_idx in range(total_frames):
            t = frame_idx / fps
            progress = frame_idx / max(1, total_frames - 1)
            img = Image.new("RGB", (width, height), (28, 36, 52))
            draw = ImageDraw.Draw(img)

            if scene == "dashcam":
                # Daytime dashcam: moving road + changing traffic light + overtaking car
                draw.rectangle([0, 0, width, 165], fill=(176, 214, 246))
                draw.rectangle([0, 165, width, height], fill=(74, 80, 92))
                # Moving dashed road center line
                offset = int((t * 90) % 48)
                for y in range(175 + offset, height, 48):
                    draw.line([(320, y), (320, min(height, y + 24))], fill=(250, 208, 60), width=5)
                # Moving vehicle across left-to-right
                car_x = int(60 + progress * 340)
                _draw_car(draw, car_x, 178, 128, 72, (47, 128, 237))
                # Traffic signal changes green -> yellow -> red across timeline
                draw.rounded_rectangle([560, 56, 592, 134], radius=4, fill=(32, 36, 44))
                light_col = (39, 174, 96) if t < duration_sec * 0.4 else ((242, 201, 76) if t < duration_sec * 0.7 else (235, 87, 87))
                light_y = 112 if t < duration_sec * 0.4 else (90 if t < duration_sec * 0.7 else 68)
                draw.ellipse([568, light_y - 8, 584, light_y + 8], fill=light_col)
                phase_tag = "CRUISE" if t < duration_sec * 0.4 else ("BRAKE" if t < duration_sec * 0.7 else "STOP")
            elif scene == "warehouse":
                # Scene cut halfway through (aisle A -> loading dock B)
                second_half = t >= duration_sec / 2.0
                bg = (224, 228, 234) if not second_half else (210, 222, 236)
                draw.rectangle([0, 0, width, 240], fill=bg)
                draw.rectangle([0, 240, width, height], fill=(154, 162, 172))
                pan_x = int(math.sin(progress * math.pi * 2) * 35)
                for rx in (40 + pan_x, 490 + pan_x):
                    draw.rectangle([rx, 64, rx + 96, 240], fill=(112, 122, 138), outline=(60, 68, 80), width=2)
                forklift_x = int(120 + progress * 280)
                draw.rounded_rectangle([forklift_x, 168, forklift_x + 112, 252], radius=6, fill=(242, 184, 36), outline=(34, 38, 46), width=2)
                beacon_col = (235, 87, 87) if (frame_idx // 3) % 2 == 0 else (255, 220, 120)
                draw.ellipse([forklift_x + 48, 152, forklift_x + 64, 168], fill=beacon_col)
                phase_tag = "AISLE A" if not second_half else "SCENE CUT: DOCK B"
            else:  # crosswalk_night
                draw.rectangle([0, 0, width, 168], fill=(22, 32, 56))
                draw.rectangle([0, 168, width, height], fill=(50, 56, 68))
                for sx in range(70, 570, 56):
                    draw.rectangle([sx, 252, sx + 32, 316], fill=(226, 230, 236))
                ped_x = int(90 + progress * 410)
                _draw_pedestrian(draw, ped_x, 164, 42, 92)
                beacon_on = (frame_idx // 4) % 2 == 0
                draw.ellipse([540, 68, 572, 100], fill=(250, 204, 52) if beacon_on else (110, 96, 52))
                phase_tag = "NIGHT CROSSING"

            # HUD header + timeline bar
            draw.rectangle([0, 0, width, 34], fill=(18, 24, 36))
            draw.text((12, 10), f"{filename} | {phase_tag} | t={t:04.1f}s / {duration_sec:04.1f}s", fill=(244, 246, 250))
            draw.rectangle([16, height - 18, width - 16, height - 10], fill=(45, 52, 66))
            bar_w = int((width - 32) * progress)
            draw.rectangle([16, height - 18, 16 + bar_w, height - 10], fill=(24, 144, 255))

            proc.stdin.write(img.tobytes())

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait(timeout=30)
        if ret != 0:
            raise RuntimeError(f"ffmpeg exited with {ret}: {stderr_out}")
        return out_path.read_bytes()
    finally:
        out_path.unlink(missing_ok=True)


# ── Task Configurations ───────────────────────────────────────────────────────

IMAGE_TASK_CONFIG: dict[str, Any] = {
    "attributes": [],
    "commonAttributeConfigurable": False,
    "tools": [
        {
            "tool": "rectTool",
            "config": {
                "isShowCursor": False,
                "showConfirm": False,
                "skipWhileNoDependencies": False,
                "drawOutsideTarget": False,
                "copyBackwardResult": False,
                "minWidth": 1,
                "attributeConfigurable": True,
                "textConfigurable": False,
                "textCheckType": 4,
                "customFormat": "",
                "attributes": [
                    {"color": "#1890ff", "key": "Vehicle", "value": "vehicle"},
                    {"color": "#52c41a", "key": "Pedestrian", "value": "pedestrian"},
                    {"color": "#722ed1", "key": "Traffic Sign", "value": "traffic_sign"},
                ],
            },
        },
        {
            "tool": "polygonTool",
            "config": {
                "isShowCursor": False,
                "showConfirm": False,
                "skipWhileNoDependencies": False,
                "drawOutsideTarget": False,
                "copyBackwardResult": False,
                "lineType": 0,
                "lowerLimitPointNum": 3,
                "attributeConfigurable": True,
                "textConfigurable": False,
                "textCheckType": 4,
                "customFormat": "",
                "attributes": [
                    {"color": "#fa8c16", "key": "Drivable Area", "value": "drivable_area"},
                    {"color": "#13c2c2", "key": "Crosswalk", "value": "crosswalk"},
                ],
            },
        },
        {
            "tool": "lineTool",
            "config": {
                "isShowCursor": False,
                "lineType": 0,
                "lineColor": 0,
                "edgeAdsorption": False,
                "lowerLimitPointNum": 2,
                "attributeConfigurable": True,
                "textConfigurable": False,
                "textCheckType": 4,
                "customFormat": "",
                "attributes": [
                    {"color": "#fadb14", "key": "Lane Line", "value": "lane_line"},
                ],
            },
        },
        {
            "tool": "pointTool",
            "config": {
                "isShowCursor": False,
                "upperLimit": 20,
                "attributeConfigurable": True,
                "textConfigurable": False,
                "textCheckType": 4,
                "customFormat": "",
                "attributes": [
                    {"color": "#eb2f96", "key": "Landmark", "value": "landmark"},
                ],
            },
        },
        {
            "tool": "tagTool",
            "config": {
                "attributes": [
                    {
                        "key": "Weather",
                        "value": "weather",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "Sunny", "value": "sunny", "isDefault": False},
                            {"key": "Cloudy", "value": "cloudy", "isDefault": False},
                            {"key": "Night", "value": "night", "isDefault": False},
                        ],
                    },
                    {
                        "key": "Scene Type",
                        "value": "scene_type",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "Urban", "value": "urban", "isDefault": False},
                            {"key": "Highway", "value": "highway", "isDefault": False},
                            {"key": "Warehouse", "value": "warehouse", "isDefault": False},
                        ],
                    },
                ]
            },
        },
        {
            "tool": "textTool",
            "config": {
                "attributes": [
                    {
                        "key": "Scene Notes",
                        "value": "scene_notes",
                        "type": "string",
                        "required": False,
                        "defaultValue": "",
                        "maxLength": 300,
                        "stringType": "text",
                    }
                ]
            },
        },
    ],
}

AUDIO_TASK_CONFIG: dict[str, Any] = {
    "tools": [
        {
            "tool": "audioSegmentTool",
            "config": {
                "attributes": [
                    {"key": "Speech", "value": "speech", "color": "#ff6600"},
                    {"key": "Music", "value": "music", "color": "#1890ff"},
                    {"key": "Event / Noise", "value": "noise", "color": "#52c41a"},
                ]
            },
        },
        {
            "tool": "audioFrameTool",
            "config": {
                "attributes": [
                    {"key": "Speaker Turn", "value": "speaker_turn", "color": "#eb2f96"},
                    {"key": "Acoustic Peak", "value": "acoustic_peak", "color": "#722ed1"},
                ]
            },
        },
        {
            "tool": "tagTool",
            "config": {
                "attributes": [
                    {
                        "key": "Language",
                        "value": "language",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "English", "value": "en", "isDefault": False},
                            {"key": "Chinese", "value": "zh", "isDefault": False},
                            {"key": "Mixed", "value": "mixed", "isDefault": False},
                        ],
                    },
                    {
                        "key": "Audio Quality",
                        "value": "audio_quality",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "Clean", "value": "clean", "isDefault": False},
                            {"key": "Noisy", "value": "noisy", "isDefault": False},
                        ],
                    },
                ]
            },
        },
        {
            "tool": "textTool",
            "config": {
                "attributes": [
                    {
                        "key": "Transcript Summary",
                        "value": "transcript_summary",
                        "type": "string",
                        "required": False,
                        "defaultValue": "",
                        "maxLength": 400,
                        "stringType": "text",
                    }
                ]
            },
        },
    ],
    "attributes": [],
    "commonAttributeConfigurable": False,
}

VIDEO_TASK_CONFIG: dict[str, Any] = {
    "tools": [
        {
            "tool": "videoSegmentTool",
            "config": {
                "attributes": [
                    {"key": "Action", "value": "action", "color": "#1890ff"},
                    {"key": "Scene Cut", "value": "scene_cut", "color": "#fa8c16"},
                    {"key": "Highlight", "value": "highlight", "color": "#52c41a"},
                ]
            },
        },
        {
            "tool": "videoFrameTool",
            "config": {
                "attributes": [
                    {"key": "Keyframe", "value": "keypoint", "color": "#eb2f96"},
                    {"key": "Event Marker", "value": "event_marker", "color": "#722ed1"},
                ]
            },
        },
        {
            "tool": "tagTool",
            "config": {
                "attributes": [
                    {
                        "key": "Camera Motion",
                        "value": "camera_motion",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "Static", "value": "static", "isDefault": False},
                            {"key": "Pan", "value": "pan", "isDefault": False},
                            {"key": "Tracking", "value": "tracking", "isDefault": False},
                        ],
                    },
                    {
                        "key": "Lighting",
                        "value": "lighting",
                        "type": "enum",
                        "required": False,
                        "options": [
                            {"key": "Day", "value": "day", "isDefault": False},
                            {"key": "Night", "value": "night", "isDefault": False},
                        ],
                    },
                ]
            },
        },
        {
            "tool": "textTool",
            "config": {
                "attributes": [
                    {
                        "key": "Clip Summary",
                        "value": "clip_summary",
                        "type": "string",
                        "required": False,
                        "defaultValue": "",
                        "maxLength": 400,
                        "stringType": "text",
                    }
                ]
            },
        },
    ],
    "attributes": [],
    "commonAttributeConfigurable": False,
}


def _build_image_preannotation_jsonl() -> bytes:
    """Create a valid .jsonl pre-annotation file for crosswalk_preann_03.png."""
    record = {
        "sample_name": "crosswalk_preann_03.png",
        "config": {
            "rectTool": [
                {"color": "#1890ff", "key": "Vehicle", "value": "vehicle"},
                {"color": "#52c41a", "key": "Pedestrian", "value": "pedestrian"},
            ],
            "polygonTool": [
                {"color": "#13c2c2", "key": "Crosswalk", "value": "crosswalk"},
            ],
            "lineTool": [
                {"color": "#fadb14", "key": "Lane Line", "value": "lane_line"},
            ],
            "pointTool": [
                {"color": "#eb2f96", "key": "Landmark", "value": "landmark"},
            ],
        },
        "meta_data": {"width": 800, "height": 500, "rotate": 0},
        "annotations": {
            "rectTool": {
                "toolName": "rectTool",
                "result": [
                    {
                        "id": "pre-rect-1",
                        "order": 1,
                        "x": 130,
                        "y": 236,
                        "width": 166,
                        "height": 94,
                        "label": "vehicle",
                    },
                    {
                        "id": "pre-rect-2",
                        "order": 2,
                        "x": 468,
                        "y": 250,
                        "width": 52,
                        "height": 116,
                        "label": "pedestrian",
                    },
                ],
            },
            "polygonTool": {
                "toolName": "polygonTool",
                "result": [
                    {
                        "id": "pre-poly-1",
                        "order": 3,
                        "type": "line",
                        "points": [
                            {"x": 96, "y": 374},
                            {"x": 704, "y": 374},
                            {"x": 744, "y": 456},
                            {"x": 56, "y": 456},
                        ],
                        "label": "crosswalk",
                    }
                ],
            },
            "lineTool": {
                "toolName": "lineTool",
                "result": [
                    {
                        "id": "pre-line-1",
                        "order": 4,
                        "type": "line",
                        "points": [{"x": 74, "y": 368}, {"x": 726, "y": 368}],
                        "label": "lane_line",
                    }
                ],
            },
            "pointTool": {
                "toolName": "pointTool",
                "result": [
                    {"id": "pre-pt-1", "order": 5, "x": 664, "y": 152, "label": "landmark"},
                ],
            },
        },
    }
    return (json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8")


async def seed() -> None:
    from labelu.main import app  # Imported lazily so env vars are set first

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://preview.local") as client:
        # 1. Signup (idempotent) + Login
        signup_resp = await client.post(
            "/api/v1/users/signup",
            json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
        )
        if signup_resp.status_code not in (201, 400):
            raise RuntimeError(f"Signup failed: {signup_resp.status_code} {signup_resp.text}")

        login_resp = await client.post(
            "/api/v1/users/login",
            json={"username": DEMO_USERNAME, "password": DEMO_PASSWORD},
        )
        if login_resp.status_code != 200:
            raise RuntimeError(f"Login failed: {login_resp.status_code} {login_resp.text}")

        raw_token = login_resp.json()["data"]["token"]
        token = raw_token if raw_token.startswith("Bearer ") else f"Bearer {raw_token}"
        headers = {"Authorization": token}

        # 2. Skip if demo tasks already exist
        tasks_resp = await client.get("/api/v1/tasks", params={"page": 0, "size": 10}, headers=headers)
        if tasks_resp.status_code == 200 and tasks_resp.json().get("meta_data", {}).get("total", 0) > 0:
            print("Preview database already seeded; skipping.", flush=True)
            return

        # ── 3. Seed Image Annotation Demo Task (5 samples + .jsonl pre-annotation) ──
        img_task = await client.post(
            "/api/v1/tasks",
            headers=headers,
            json={
                "name": "[Preview] Image Annotation Demo",
                "description": (
                    "Multi-tool image demo (rect, polygon, line, point, global tags/text) "
                    "covering DONE / SKIPPED / NEW states, .jsonl pre-annotation, and Mock AI Auto-Label."
                ),
                "tips": (
                    "Try triage filters (State / Pre-annotated / Filename), pre-annotation review on "
                    "crosswalk_preann_03.png, single/batch AI Auto-Label, and COCO/JSON export."
                ),
                "media_type": "IMAGE",
            },
        )
        img_task.raise_for_status()
        img_task_id = img_task.json()["data"]["id"]

        patch_img = await client.patch(
            f"/api/v1/tasks/{img_task_id}",
            headers=headers,
            json={
                "media_type": "IMAGE",
                "config": json.dumps(IMAGE_TASK_CONFIG, ensure_ascii=False),
            },
        )
        patch_img.raise_for_status()

        img_specs = [
            ("street_scene_01.png", "street", "DONE"),
            ("highway_lanes_02.png", "highway", "SKIPPED"),
            ("crosswalk_preann_03.png", "crosswalk", "NEW"),
            ("warehouse_forklift_04.png", "warehouse", "NEW"),
            ("parking_night_05.png", "parking_night", "NEW"),
        ]

        street_done_result = {
            "valid": True,
            "width": 800,
            "height": 500,
            "rotate": 0,
            "rectTool": {
                "toolName": "rectTool",
                "result": [
                    {
                        "id": "img-rect-1",
                        "order": 1,
                        "x": 96,
                        "y": 248,
                        "width": 176,
                        "height": 96,
                        "label": "vehicle",
                    },
                    {
                        "id": "img-rect-2",
                        "order": 2,
                        "x": 454,
                        "y": 196,
                        "width": 208,
                        "height": 140,
                        "label": "vehicle",
                    },
                    {
                        "id": "img-rect-3",
                        "order": 3,
                        "x": 318,
                        "y": 262,
                        "width": 44,
                        "height": 108,
                        "label": "pedestrian",
                    },
                ],
            },
            "polygonTool": {
                "toolName": "polygonTool",
                "result": [
                    {
                        "id": "img-poly-1",
                        "order": 4,
                        "type": "line",
                        "points": [
                            {"x": 58, "y": 362},
                            {"x": 742, "y": 362},
                            {"x": 786, "y": 484},
                            {"x": 14, "y": 484},
                        ],
                        "label": "drivable_area",
                    }
                ],
            },
            "lineTool": {
                "toolName": "lineTool",
                "result": [
                    {
                        "id": "img-line-1",
                        "order": 5,
                        "type": "line",
                        "points": [
                            {"x": 400, "y": 360},
                            {"x": 400, "y": 484},
                        ],
                        "label": "lane_line",
                    }
                ],
            },
            "pointTool": {
                "toolName": "pointTool",
                "result": [
                    {"id": "img-pt-1", "order": 6, "x": 698, "y": 168, "label": "landmark"},
                ],
            },
            "tagTool": {
                "toolName": "tagTool",
                "result": [
                    {"id": "img-tag-1", "type": "tag", "value": {"weather": ["sunny"]}},
                    {"id": "img-tag-2", "type": "tag", "value": {"scene_type": ["urban"]}},
                ],
            },
            "textTool": {
                "toolName": "textTool",
                "result": [
                    {
                        "id": "img-text-1",
                        "type": "text",
                        "value": {"scene_notes": "Daytime urban street with sedan, bus, and pedestrian."},
                    }
                ],
            },
        }

        img_sample_cmds = []
        for fname, scene, state in img_specs:
            png_bytes = make_demo_png(scene, fname)
            up = await client.post(
                f"/api/v1/tasks/{img_task_id}/attachments",
                headers=headers,
                files={"file": (fname, png_bytes, "image/png")},
            )
            up.raise_for_status()
            file_id = up.json()["data"]["id"]
            if state == "DONE":
                sample_data = {"result": json.dumps(street_done_result, ensure_ascii=False)}
            else:
                sample_data = {"result": json.dumps({"valid": True, "width": 800, "height": 500})}
            img_sample_cmds.append({"file_id": file_id, "data": sample_data})

        created_img = await client.post(
            f"/api/v1/tasks/{img_task_id}/samples",
            headers=headers,
            json=img_sample_cmds,
        )
        created_img.raise_for_status()
        img_ids = created_img.json()["data"]["ids"]

        # Mark sample 1 DONE (9 annotations incl. tag/text) and sample 2 SKIPPED
        await client.patch(
            f"/api/v1/tasks/{img_task_id}/samples/{img_ids[0]}",
            headers=headers,
            json={
                "data": img_sample_cmds[0]["data"],
                "annotated_count": 9,
                "state": "DONE",
            },
        )
        await client.patch(
            f"/api/v1/tasks/{img_task_id}/samples/{img_ids[1]}",
            headers=headers,
            json={"state": "SKIPPED"},
        )

        # Upload and register .jsonl pre-annotation for crosswalk_preann_03.png
        pre_up = await client.post(
            f"/api/v1/tasks/{img_task_id}/attachments",
            headers=headers,
            files={
                "file": (
                    "preview_image_preannotations.jsonl",
                    _build_image_preannotation_jsonl(),
                    "application/jsonl",
                )
            },
        )
        pre_up.raise_for_status()
        pre_file_id = pre_up.json()["data"]["id"]
        pre_create = await client.post(
            f"/api/v1/tasks/{img_task_id}/pre_annotations",
            headers=headers,
            json=[{"file_id": pre_file_id}],
        )
        pre_create.raise_for_status()

        # ── 4. Seed Audio Annotation Demo Task (4 distinct acoustic clips) ──
        audio_task = await client.post(
            "/api/v1/tasks",
            headers=headers,
            json={
                "name": "[Preview] Audio Annotation Demo",
                "description": (
                    "Varied acoustic waveforms (speech bursts, dialogue turns, percussion spikes, ambient chords) "
                    "with segment/frame tools, global tags/transcript, and DONE / SKIPPED / NEW states."
                ),
                "tips": "Try waveform zoom (+/-), segment drag, frame markers, global tags, and searching 'meeting'.",
                "media_type": "AUDIO",
            },
        )
        audio_task.raise_for_status()
        audio_task_id = audio_task.json()["data"]["id"]

        patch_audio = await client.patch(
            f"/api/v1/tasks/{audio_task_id}",
            headers=headers,
            json={
                "media_type": "AUDIO",
                "config": json.dumps(AUDIO_TASK_CONFIG, ensure_ascii=False),
            },
        )
        patch_audio.raise_for_status()

        audio_specs = [
            ("speech_meeting_20s.wav", 20, "speech", 220.0, "DONE"),
            ("meeting_notes_12s.wav", 12, "dialogue", 260.0, "SKIPPED"),
            ("percussion_events_10s.wav", 10, "percussion", 310.0, "NEW"),
            ("ambient_podcast_15s.wav", 15, "ambient", 246.94, "NEW"),
        ]
        audio_done_result = {
            "valid": True,
            "duration": 20.0,
            "audioSegmentTool": {
                "toolName": "audioSegmentTool",
                "result": [
                    {"id": "aud-seg-1", "order": 1, "start": 1.2, "end": 5.4, "label": "speech"},
                    {"id": "aud-seg-2", "order": 2, "start": 3.8, "end": 8.2, "label": "music"},
                    {"id": "aud-seg-3", "order": 3, "start": 11.5, "end": 16.4, "label": "noise"},
                ],
            },
            "audioFrameTool": {
                "toolName": "audioFrameTool",
                "result": [
                    {"id": "aud-frm-1", "order": 4, "time": 9.8, "label": "speaker_turn"},
                    {"id": "aud-frm-2", "order": 5, "time": 14.0, "label": "acoustic_peak"},
                ],
            },
            "tagTool": {
                "toolName": "tagTool",
                "result": [
                    {"id": "aud-tag-1", "type": "tag", "value": {"language": ["en"]}},
                    {"id": "aud-tag-2", "type": "tag", "value": {"audio_quality": ["clean"]}},
                ],
            },
            "textTool": {
                "toolName": "textTool",
                "result": [
                    {
                        "id": "aud-text-1",
                        "type": "text",
                        "value": {"transcript_summary": "Opening meeting remarks with speaker transition at 9.8s."},
                    }
                ],
            },
        }

        audio_sample_cmds = []
        for fname, dur, style, freq, state in audio_specs:
            wav_bytes = make_demo_wav(dur, style=style, base_freq=freq)
            up = await client.post(
                f"/api/v1/tasks/{audio_task_id}/attachments",
                headers=headers,
                files={"file": (fname, wav_bytes, "audio/wav")},
            )
            up.raise_for_status()
            file_id = up.json()["data"]["id"]
            sample_data = (
                {"result": json.dumps(audio_done_result, ensure_ascii=False)}
                if state == "DONE"
                else {"result": json.dumps({"valid": True})}
            )
            audio_sample_cmds.append({"file_id": file_id, "data": sample_data})

        created_audio = await client.post(
            f"/api/v1/tasks/{audio_task_id}/samples",
            headers=headers,
            json=audio_sample_cmds,
        )
        created_audio.raise_for_status()
        audio_ids = created_audio.json()["data"]["ids"]

        await client.patch(
            f"/api/v1/tasks/{audio_task_id}/samples/{audio_ids[0]}",
            headers=headers,
            json={
                "data": audio_sample_cmds[0]["data"],
                "annotated_count": 8,
                "state": "DONE",
            },
        )
        await client.patch(
            f"/api/v1/tasks/{audio_task_id}/samples/{audio_ids[1]}",
            headers=headers,
            json={"state": "SKIPPED"},
        )

        # ── 5. Seed Video Annotation Demo Task (3 lightweight H.264 MP4 clips) ──
        video_specs = [
            ("traffic_dashcam_10s.mp4", "dashcam", 10, "DONE"),
            ("warehouse_patrol_08s.mp4", "warehouse", 8, "NEW"),
            ("crosswalk_night_06s.mp4", "crosswalk_night", 6, "SKIPPED"),
        ]
        video_done_result = {
            "valid": True,
            "width": 640,
            "height": 360,
            "duration": 10.0,
            "videoSegmentTool": {
                "toolName": "videoSegmentTool",
                "result": [
                    {"id": "vid-seg-1", "order": 1, "start": 0.5, "end": 4.0, "label": "action"},
                    {"id": "vid-seg-2", "order": 2, "start": 4.2, "end": 7.0, "label": "highlight"},
                    {"id": "vid-seg-3", "order": 3, "start": 7.2, "end": 9.5, "label": "scene_cut"},
                ],
            },
            "videoFrameTool": {
                "toolName": "videoFrameTool",
                "result": [
                    {"id": "vid-frm-1", "order": 4, "time": 4.0, "label": "keypoint"},
                    {"id": "vid-frm-2", "order": 5, "time": 7.0, "label": "event_marker"},
                ],
            },
            "tagTool": {
                "toolName": "tagTool",
                "result": [
                    {"id": "vid-tag-1", "type": "tag", "value": {"camera_motion": ["tracking"]}},
                    {"id": "vid-tag-2", "type": "tag", "value": {"lighting": ["day"]}},
                ],
            },
            "textTool": {
                "toolName": "textTool",
                "result": [
                    {
                        "id": "vid-text-1",
                        "type": "text",
                        "value": {"clip_summary": "Dashcam cruise phase transitioning to yellow/red stop at 7.0s."},
                    }
                ],
            },
        }

        video_assets: list[tuple[str, bytes, str]] = []
        for fname, scene, dur, state in video_specs:
            mp4_bytes = make_demo_mp4(scene, fname, duration_sec=dur)
            if mp4_bytes:
                video_assets.append((fname, mp4_bytes, state))

        video_task_id: int | None = None
        if video_assets:
            video_task = await client.post(
                "/api/v1/tasks",
                headers=headers,
                json={
                    "name": "[Preview] Video Annotation Demo",
                    "description": (
                        "Animated H.264 MP4 clips with video segments, keyframes, global tags/summary, "
                        "and DONE / NEW / SKIPPED states."
                    ),
                    "tips": "Try scrubbing timeline segments, dragging boundaries, setting playback rate, and triage filters.",
                    "media_type": "VIDEO",
                },
            )
            video_task.raise_for_status()
            video_task_id = video_task.json()["data"]["id"]

            patch_video = await client.patch(
                f"/api/v1/tasks/{video_task_id}",
                headers=headers,
                json={
                    "media_type": "VIDEO",
                    "config": json.dumps(VIDEO_TASK_CONFIG, ensure_ascii=False),
                },
            )
            patch_video.raise_for_status()

            video_sample_cmds = []
            for fname, mp4_bytes, state in video_assets:
                up = await client.post(
                    f"/api/v1/tasks/{video_task_id}/attachments",
                    headers=headers,
                    files={"file": (fname, mp4_bytes, "video/mp4")},
                )
                up.raise_for_status()
                file_id = up.json()["data"]["id"]
                sample_data = (
                    {"result": json.dumps(video_done_result, ensure_ascii=False)}
                    if state == "DONE"
                    else {"result": json.dumps({"valid": True, "width": 640, "height": 360})}
                )
                video_sample_cmds.append({"file_id": file_id, "data": sample_data})

            created_video = await client.post(
                f"/api/v1/tasks/{video_task_id}/samples",
                headers=headers,
                json=video_sample_cmds,
            )
            created_video.raise_for_status()
            video_ids = created_video.json()["data"]["ids"]

            for idx, (_, _, state) in enumerate(video_assets):
                if state == "DONE":
                    await client.patch(
                        f"/api/v1/tasks/{video_task_id}/samples/{video_ids[idx]}",
                        headers=headers,
                        json={
                            "data": video_sample_cmds[idx]["data"],
                            "annotated_count": 8,
                            "state": "DONE",
                        },
                    )
                elif state == "SKIPPED":
                    await client.patch(
                        f"/api/v1/tasks/{video_task_id}/samples/{video_ids[idx]}",
                        headers=headers,
                        json={"state": "SKIPPED"},
                    )

        print(
            f"Seeded preview data: user={DEMO_USERNAME}, "
            f"image_task_id={img_task_id} ({len(img_ids)} samples + .jsonl pre-annotation), "
            f"audio_task_id={audio_task_id} ({len(audio_ids)} samples), "
            f"video_task_id={video_task_id} ({len(video_assets)} samples)",
            flush=True,
        )


def main() -> int:
    try:
        asyncio.run(seed())
        return 0
    except Exception as exc:
        print(f"ERROR seeding preview data: {exc}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
