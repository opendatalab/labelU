"""Idempotent preview data seeder for ephemeral LabelU PR preview environments.

Creates a default demo account and ready-to-annotate Image & Audio tasks using
LabelU's own FastAPI app in-process (httpx ASGITransport), so all password
hashes, thumbnails, storage paths, and DB rows follow the exact PR schema.
"""

from __future__ import annotations

import asyncio
import io
import json
import math
import os
import struct
import sys
from typing import Any

import httpx
from PIL import Image, ImageDraw

DEMO_USERNAME = os.environ.get("PREVIEW_DEMO_USER", "demo@example.com")
DEMO_PASSWORD = os.environ.get("PREVIEW_DEMO_PASSWORD", "Demo123456")


def make_demo_png(title: str, bg_rgb: tuple[int, int, int], accent_rgb: tuple[int, int, int]) -> bytes:
    """Generate a clean 800x500 PNG with distinct geometric targets for bbox/polygon testing."""
    img = Image.new("RGB", (800, 500), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Subtle grid
    for x in range(0, 800, 50):
        draw.line([(x, 0), (x, 500)], fill=(255, 255, 255), width=1)
    for y in range(0, 500, 50):
        draw.line([(0, y), (800, y)], fill=(255, 255, 255), width=1)

    # Distinct target shapes
    draw.rectangle([90, 90, 340, 290], fill=accent_rgb, outline=(30, 30, 30), width=4)
    draw.polygon([(460, 120), (690, 150), (650, 370), (430, 320)], fill=(255, 196, 61), outline=(30, 30, 30), width=4)
    draw.ellipse([160, 320, 320, 460], fill=(76, 175, 80), outline=(30, 30, 30), width=4)

    # Header banner
    draw.rectangle([0, 0, 800, 44], fill=(24, 34, 48))
    draw.text((16, 15), f"LabelU Preview Sample: {title}", fill=(255, 255, 255))

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_demo_wav(duration_sec: int, base_freq: float = 220.0, sample_rate: int = 8000) -> bytes:
    """Synthesize a playable 16-bit mono WAV with varying waveform envelope."""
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

    notes = [1.0, 1.122, 1.26, 1.498, 1.682, 1.498, 1.26, 1.0]
    for i in range(n):
        t = i / sample_rate
        burst = 0.25 + 0.75 * abs(math.sin(math.pi * t / 1.8)) * (0.6 + 0.4 * math.sin(2 * math.pi * t / 5.5))
        freq = base_freq * notes[int(t * 2) % len(notes)]
        val = int(math.sin(2 * math.pi * freq * t) * 14000 * burst)
        struct.pack_into("<h", buf, 44 + i * 2, max(-32767, min(32767, val)))
    return bytes(buf)


IMAGE_TASK_CONFIG: dict[str, Any] = {
    "attributes": [
        {"color": "#ff6600", "key": "Scene", "value": "scene"},
    ],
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
                    {"color": "#1890ff", "key": "Object", "value": "object"},
                    {"color": "#52c41a", "key": "Vehicle", "value": "vehicle"},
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
                "minPointAmount": 3,
                "attributeConfigurable": True,
                "textConfigurable": False,
                "textCheckType": 4,
                "customFormat": "",
                "attributes": [
                    {"color": "#fa8c16", "key": "Region", "value": "region"},
                ],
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
                    {"key": "Noise", "value": "noise", "color": "#52c41a"},
                ]
            },
        },
        {
            "tool": "audioFrameTool",
            "config": {
                "attributes": [
                    {"key": "Keypoint", "value": "keypoint", "color": "#eb2f96"},
                ]
            },
        },
    ],
    "attributes": [],
    "commonAttributeConfigurable": False,
}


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

        # 3. Seed Image Annotation Demo Task
        img_task = await client.post(
            "/api/v1/tasks",
            headers=headers,
            json={
                "name": "[Preview] Image Annotation Demo",
                "description": "Pre-seeded image bbox & polygon demo for PR preview acceptance.",
                "tips": "Try drawing bounding boxes, polygons, searching filenames, and exporting COCO/JSON.",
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
            ("street_scene_01.png", (232, 240, 254), (66, 133, 244), True),
            ("object_detect_02.png", (236, 250, 241), (52, 168, 83), False),
            ("warehouse_03.png", (254, 243, 232), (251, 140, 0), False),
            ("traffic_night_04.png", (243, 232, 254), (142, 36, 170), False),
        ]
        img_sample_cmds = []
        for fname, bg, accent, pre_ann in img_specs:
            png_bytes = make_demo_png(fname, bg, accent)
            up = await client.post(
                f"/api/v1/tasks/{img_task_id}/attachments",
                headers=headers,
                files={"file": (fname, png_bytes, "image/png")},
            )
            up.raise_for_status()
            file_id = up.json()["data"]["id"]
            if pre_ann:
                sample_data = {
                    "result": json.dumps(
                        {
                            "valid": True,
                            "width": 800,
                            "height": 500,
                            "rectTool": {
                                "toolName": "rectTool",
                                "result": [
                                    {
                                        "id": "rect-1",
                                        "order": 1,
                                        "x": 90,
                                        "y": 90,
                                        "width": 250,
                                        "height": 200,
                                        "label": "object",
                                    }
                                ],
                            },
                            "polygonTool": {
                                "toolName": "polygonTool",
                                "result": [
                                    {
                                        "id": "poly-1",
                                        "order": 2,
                                        "points": [
                                            {"x": 460, "y": 120},
                                            {"x": 690, "y": 150},
                                            {"x": 650, "y": 370},
                                            {"x": 430, "y": 320},
                                        ],
                                        "label": "region",
                                    }
                                ],
                            },
                        },
                        ensure_ascii=False,
                    )
                }
            else:
                sample_data = {"result": json.dumps({"valid": True, "width": 800, "height": 500})}
            img_sample_cmds.append({"file_id": file_id, "data": sample_data})

        created_img = await client.post(
            f"/api/v1/tasks/{img_task_id}/samples",
            headers=headers,
            json=img_sample_cmds,
        )
        created_img.raise_for_status()
        first_img_sample_id = created_img.json()["data"]["ids"][0]
        await client.patch(
            f"/api/v1/tasks/{img_task_id}/samples/{first_img_sample_id}",
            headers=headers,
            json={
                "data": img_sample_cmds[0]["data"],
                "annotated_count": 2,
                "state": "DONE",
            },
        )

        # 4. Seed Audio Annotation Demo Task
        audio_task = await client.post(
            "/api/v1/tasks",
            headers=headers,
            json={
                "name": "[Preview] Audio Annotation Demo",
                "description": "Pre-seeded audio segment & frame demo (includes meeting_* clips for filename search).",
                "tips": "Try waveform zoom (Ctrl/Cmd + Wheel or +/-/0), segment drag, and sample filename search.",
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
            ("speech_meeting_20s.wav", 20, 220.0, True),
            ("interview_clip_15s.wav", 15, 293.66, False),
            ("meeting_notes_10s.wav", 10, 329.63, False),
            ("podcast_10s.wav", 10, 261.63, False),
        ]
        audio_sample_cmds = []
        for fname, dur, freq, pre_ann in audio_specs:
            wav_bytes = make_demo_wav(dur, base_freq=freq)
            up = await client.post(
                f"/api/v1/tasks/{audio_task_id}/attachments",
                headers=headers,
                files={"file": (fname, wav_bytes, "audio/wav")},
            )
            up.raise_for_status()
            file_id = up.json()["data"]["id"]
            if pre_ann:
                sample_data = {
                    "result": json.dumps(
                        {
                            "valid": True,
                            "audioSegmentTool": {
                                "toolName": "audioSegmentTool",
                                "result": [
                                    {"id": "seg-1", "order": 1, "start": 2.0, "end": 6.0, "label": "speech"},
                                    {"id": "seg-2", "order": 2, "start": 3.5, "end": 8.5, "label": "music"},
                                    {"id": "seg-3", "order": 3, "start": 12.0, "end": 16.5, "label": "noise"},
                                ],
                            },
                            "audioFrameTool": {
                                "toolName": "audioFrameTool",
                                "result": [
                                    {"id": "frm-1", "order": 4, "time": 10.0, "label": "keypoint"},
                                ],
                            },
                        },
                        ensure_ascii=False,
                    )
                }
            else:
                sample_data = {"result": json.dumps({"valid": True})}
            audio_sample_cmds.append({"file_id": file_id, "data": sample_data})

        created_audio = await client.post(
            f"/api/v1/tasks/{audio_task_id}/samples",
            headers=headers,
            json=audio_sample_cmds,
        )
        created_audio.raise_for_status()
        first_audio_sample_id = created_audio.json()["data"]["ids"][0]
        await client.patch(
            f"/api/v1/tasks/{audio_task_id}/samples/{first_audio_sample_id}",
            headers=headers,
            json={
                "data": audio_sample_cmds[0]["data"],
                "annotated_count": 4,
                "state": "DONE",
            },
        )

        print(
            f"Seeded preview data: user={DEMO_USERNAME}, "
            f"image_task_id={img_task_id} (4 samples), audio_task_id={audio_task_id} (4 samples)",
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
