import io
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import openpyxl
import pytest

from labelu.internal.application.service import text_sample


def _xlsx_bytes(rows):
    workbook = openpyxl.Workbook()
    sheet = workbook.active
    for row in rows:
        sheet.append(row)
    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def test_parse_txt_jsonl_and_json_datasets():
    assert text_sample.parse_text_dataset(
        "samples.txt", "\ufeff第一条\n\n  第二条  \n".encode("utf-8")
    ) == [{"text": "第一条"}, {"text": "第二条"}]

    jsonl = "\n".join(
        [
            json.dumps(
                {
                    "text": "文本",
                    "tags": {"scene": ["售后"]},
                    "texts": {"response": "已处理"},
                },
                ensure_ascii=False,
            ),
            json.dumps({"query": "问题", "label": "P0"}, ensure_ascii=False),
        ]
    ).encode("utf-8")
    assert text_sample.parse_text_dataset("samples.jsonl", jsonl) == [
        {
            "text": "文本",
            "tags": {"scene": ["售后"]},
            "texts": {"response": "已处理"},
        },
        {"text": "问题", "labels": ["P0"]},
    ]

    payload = json.dumps([{"text": "数组第一项"}, {"query": "数组第二项"}]).encode(
        "utf-8"
    )
    assert text_sample.parse_text_dataset("samples.json", payload) == [
        {"text": "数组第一项"},
        {"text": "数组第二项"},
    ]


def test_parse_xlsx_dataset_without_decoding_binary_content():
    content = _xlsx_bytes([["text", "label"], ["中文文本", "P0"], ["仅文本", None]])
    assert text_sample.parse_text_dataset("samples.xlsx", content) == [
        {"text": "中文文本", "labels": ["P0"]},
        {"text": "仅文本", "labels": []},
    ]


def test_parse_jsonl_reports_the_invalid_line():
    with pytest.raises(ValueError, match="jsonl line 2 parse failed"):
        text_sample.parse_text_dataset("samples.jsonl", b'{"text":"ok"}\nnot-json')


def test_import_text_dataset_reads_attachments_as_bytes(monkeypatch):
    content = _xlsx_bytes([["text"], ["二进制工作簿"]])
    attachment = SimpleNamespace(
        id=7, task_id=3, filename="samples.xlsx", path="upload/3/samples.xlsx"
    )
    task = SimpleNamespace(media_type="TEXT")
    query = MagicMock()
    query.filter.return_value.first.return_value = attachment
    db = MagicMock()
    db.query.return_value = query

    class BinaryStorage:
        def read_bytes(self, path):
            assert path == attachment.path
            return content

        def read_text(self, path):
            raise AssertionError("XLSX attachments must not be decoded as UTF-8 text")

    monkeypatch.setattr(
        text_sample,
        "begin_transaction",
        lambda db: __import__("contextlib").nullcontext(),
    )
    monkeypatch.setattr(text_sample.crud_task, "get", lambda **kwargs: task)
    monkeypatch.setattr(text_sample, "assert_task_access", lambda task, user: None)
    monkeypatch.setattr(text_sample, "get_storage_backend", lambda: BinaryStorage())
    create_samples = MagicMock(return_value=[11])
    monkeypatch.setattr(text_sample, "create_text_samples", create_samples)

    result = text_sample.import_text_dataset(db, 3, 7, SimpleNamespace(id=1))

    assert result == {"imported": 1, "ids": [11]}
    rows = create_samples.call_args.args[2]
    assert rows == [{"text": "二进制工作簿", "labels": []}]
