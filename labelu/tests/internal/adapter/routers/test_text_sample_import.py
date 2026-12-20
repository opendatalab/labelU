import io
import json
import shutil
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from labelu.internal.common.config import settings


@pytest.fixture(autouse=True)
def clean_uploads_between_tests():
    yield
    shutil.rmtree(Path(settings.MEDIA_ROOT) / "upload", ignore_errors=True)


def _create_text_task(client: TestClient, headers: dict) -> int:
    response = client.post(
        f"{settings.API_V1_STR}/tasks",
        headers=headers,
        json={
            "name": "text upload regression",
            "description": "text upload regression",
            "tips": "text upload regression",
            "media_type": "TEXT",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]["id"]


def _upload(
    client: TestClient,
    headers: dict,
    task_id: int,
    filename: str,
    content: bytes,
) -> dict:
    response = client.post(
        f"{settings.API_V1_STR}/tasks/{task_id}/attachments",
        headers=headers,
        files={"file": (filename, content, "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def _xlsx_bytes() -> bytes:
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.append(["text", "label"])
    sheet.append(["表格文本", "P0"])
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


@pytest.mark.parametrize(
    ("filename", "content", "expected_texts"),
    [
        ("samples.txt", "\ufeff第一条\n\n第二条\n".encode("utf-8"), ["第一条", "第二条"]),
        (
            "samples.jsonl",
            json.dumps(
                {"text": " JSONL 文本 ", "tags": {"scene": ["after"]}},
                ensure_ascii=False,
            ).encode("utf-8"),
            ["JSONL 文本"],
        ),
        ("samples.xlsx", _xlsx_bytes(), ["表格文本"]),
    ],
)
def test_upload_and_import_text_datasets(
    client: TestClient,
    testuser_token_headers: dict,
    filename: str,
    content: bytes,
    expected_texts: list,
):
    task_id = _create_text_task(client, testuser_token_headers)
    attachment = _upload(client, testuser_token_headers, task_id, filename, content)

    response = client.post(
        f"{settings.API_V1_STR}/tasks/{task_id}/samples/import-text",
        headers=testuser_token_headers,
        json={"attachment_id": attachment["id"]},
    )

    assert response.status_code == 201, response.text
    assert response.json()["data"]["imported"] == len(expected_texts)

    samples = client.get(
        f"{settings.API_V1_STR}/tasks/{task_id}/samples",
        headers=testuser_token_headers,
        params={"page": 0, "size": 100},
    )
    assert samples.status_code == 200, samples.text
    sample_data = samples.json()["data"]
    assert len(sample_data) == len(expected_texts)
    for sample, expected_text in zip(sample_data, expected_texts):
        text_response = client.get(sample["file"]["url"])
        assert text_response.status_code == 200, text_response.text
        assert text_response.content.decode("utf-8") == expected_text


def test_upload_legacy_text_pre_annotation_sample(
    client: TestClient, testuser_token_headers: dict
):
    """The originally downloaded text sample uses file_name instead of sample_name."""
    task_id = _create_text_task(client, testuser_token_headers)
    dataset = _upload(
        client, testuser_token_headers, task_id, "samples.txt", "怎么申请退款？\n".encode("utf-8")
    )
    imported = client.post(
        f"{settings.API_V1_STR}/tasks/{task_id}/samples/import-text",
        headers=testuser_token_headers,
        json={"attachment_id": dataset["id"]},
    )
    assert imported.status_code == 201, imported.text
    samples = client.get(
        f"{settings.API_V1_STR}/tasks/{task_id}/samples",
        headers=testuser_token_headers,
        params={"page": 0, "size": 100},
    ).json()["data"]
    sample_name = samples[0]["file"]["filename"]
    annotations = {
        "tagTool": {
            "toolName": "tagTool",
            "result": [
                {"id": "tag-1", "type": "tag", "value": {"scene": ["after"]}}
            ],
        },
        "textTool": {
            "toolName": "textTool",
            "result": [
                {
                    "id": "text-1",
                    "type": "text",
                    "value": {"response": "您好，在订单页申请即可"},
                }
            ],
        },
    }
    pre_annotation = _upload(
        client,
        testuser_token_headers,
        task_id,
        "sample_pre_annotation_text2.jsonl",
        (json.dumps({"file_name": sample_name, "annotations": annotations}, ensure_ascii=False) + "\n").encode(
            "utf-8"
        ),
    )

    created = client.post(
        f"{settings.API_V1_STR}/tasks/{task_id}/pre_annotations",
        headers=testuser_token_headers,
        json=[{"file_id": pre_annotation["id"]}],
    )
    assert created.status_code == 201, created.text
    assert len(created.json()["data"]["ids"]) == 1

    listed = client.get(
        f"{settings.API_V1_STR}/tasks/{task_id}/pre_annotations",
        headers=testuser_token_headers,
        params={"sample_name": sample_name, "page": 0, "size": 10},
    )
    assert listed.status_code == 200, listed.text
    assert len(listed.json()["data"]) == 1
    saved = json.loads(listed.json()["data"][0]["data"])
    assert saved["annotations"] == annotations
