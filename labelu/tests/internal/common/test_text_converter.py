import json

import openpyxl

from labelu.internal.common.converter import converter
from labelu.internal.common.storage import get_storage_backend


def _text_sample():
    result = {
        "tagTool": {
            "result": [{"value": {"severity": ["P0", "阻塞"]}}],
        },
        "textTool": {
            "result": [{"value": {"response": "人工修订答案"}}],
        },
        "_rejectReason": "需复核",
    }
    return {
        "state": "DONE",
        "data": json.dumps(
            {"result": json.dumps(result, ensure_ascii=False)}, ensure_ascii=False
        ),
        "file": {
            "filename": "sample.txt",
            "path": "upload/text-export-test/sample.txt",
        },
    }


def test_export_text_annotations_to_jsonl_and_xlsx(tmp_path):
    storage = get_storage_backend()
    storage.save_bytes(
        "原始中文问题".encode("utf-8"), "upload/text-export-test/sample.txt"
    )
    sample = _text_sample()
    config = {
        "text": {
            "tags": [{"value": "severity"}],
            "texts": [{"value": "response"}],
        }
    }

    jsonl_path = converter.convert(
        config=config,
        input_data=[sample],
        out_data_dir=tmp_path / "jsonl",
        out_data_file_name_prefix="result",
        format="JSONL",
    )
    with open(jsonl_path, encoding="utf-8") as jsonl_file:
        row = json.loads(jsonl_file.readline())
    assert row == {
        "sample_name": "sample.txt",
        "text": "原始中文问题",
        "tags": {"severity": ["P0", "阻塞"]},
        "texts": {"response": "人工修订答案"},
        "reject_reason": "需复核",
        "state": "DONE",
    }

    xlsx_path = converter.convert(
        config=config,
        input_data=[sample],
        out_data_dir=tmp_path / "xlsx",
        out_data_file_name_prefix="result",
        format="XLSX",
    )
    workbook = openpyxl.load_workbook(xlsx_path, read_only=True, data_only=True)
    rows = list(workbook.active.iter_rows(values_only=True))
    workbook.close()
    assert rows == [
        ("sample_name", "text", "state", "reject_reason", "severity", "response"),
        ("sample.txt", "原始中文问题", "DONE", "需复核", "P0|阻塞", "人工修订答案"),
    ]
