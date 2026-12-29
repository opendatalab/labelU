import json
from pathlib import Path
from tempfile import gettempdir

import pytest
from PIL import Image

from labelu.internal.common.converter import converter


def test_convert_to_json():
    # prepare data
    input_data = [
        {
            "id": 56,
            "state": "DONE",
            "data": '{"result": "{\\"width\\":1256,\\"height\\":647,\\"valid\\":true,\\"rotate\\":0,\\"rectTool\\":{\\"toolName\\":\\"rectTool\\",\\"result\\":[{\\"x\\":76.7636304422194,\\"y\\":86.75077939093666,\\"width\\":156.47058823529457,\\"height\\":86.47058823529437,\\"label\\":\\"RT\\",\\"valid\\":true,\\"isVisible\\":true,\\"id\\":\\"J3eK0yr6\\",\\"sourceID\\":\\"\\",\\"textAttribute\\":\\"\\",\\"order\\":1},{\\"x\\":68.52833632457231,\\"y\\":288.5154852732902,\\"width\\":185.29411764705938,\\"height\\":115.29411764705917,\\"label\\":\\"rectTool\\",\\"valid\\":true,\\"isVisible\\":true,\\"id\\":\\"wDIMAnat\\",\\"sourceID\\":\\"\\",\\"textAttribute\\":\\"\\",\\"order\\":2}]},\\"pointTool\\":{\\"toolName\\":\\"pointTool\\",\\"result\\":[{\\"x\\":64.41068926574877,\\"y\\":543.8096029203498,\\"isVisible\\":true,\\"label\\":\\"无标签\\",\\"valid\\":true,\\"id\\":\\"FRejHry3\\",\\"textAttribute\\":\\"\\",\\"order\\":3},{\\"x\\":257.94010103045525,\\"y\\":552.0448970379969,\\"isVisible\\":true,\\"label\\":\\"pointTool\\",\\"valid\\":true,\\"id\\":\\"Hzj1lxHB\\",\\"textAttribute\\":\\"\\",\\"order\\":4}]},\\"polygonTool\\":{\\"toolName\\":\\"polygonTool\\",\\"result\\":[{\\"id\\":\\"YBVRgJYy\\",\\"valid\\":true,\\"isVisible\\":true,\\"textAttribute\\":\\"\\",\\"points\\":[{\\"x\\":517.3518657363384,\\"y\\":78.51548527328956},{\\"x\\":472.05774808927936,\\"y\\":247.33901468505476},{\\"x\\":859.1165716186923,\\"y\\":284.3978382144666},{\\"x\\":978.528336324575,\\"y\\":144.39783821446622},{\\"x\\":686.1753951481036,\\"y\\":49.691955861524775}],\\"label\\":\\"RT\\",\\"order\\":5},{\\"id\\":\\"miH6P16a\\",\\"valid\\":true,\\"isVisible\\":true,\\"textAttribute\\":\\"\\",\\"points\\":[{\\"x\\":550.2930422069267,\\"y\\":399.6919558615258},{\\"x\\":521.4695127951619,\\"y\\":556.1625440968204},{\\"x\\":735.587159853986,\\"y\\":552.0448970379969},{\\"x\\":842.6459833833981,\\"y\\":440.8684264497612},{\\"x\\":764.4106892657508,\\"y\\":395.57430880270226},{\\"x\\":616.1753951481033,\\"y\\":374.9860735085845}],\\"label\\":\\"polygonTool\\",\\"order\\":6}]},\\"lineTool\\":{\\"toolName\\":\\"lineTool\\",\\"result\\":[{\\"points\\":[{\\"x\\":970.2930422069279,\\"y\\":57.92724997917186,\\"id\\":\\"OIuogYeu\\"},{\\"x\\":1163.8224539716343,\\"y\\":107.33901468505437,\\"id\\":\\"ZpkyExOs\\"},{\\"x\\":1097.9401010304578,\\"y\\":144.39783821446625,\\"id\\":\\"A5pOdHao\\"},{\\"x\\":970.2930422069279,\\"y\\":132.0448970379956,\\"id\\":\\"20Lx7GQZ\\"}],\\"id\\":\\"3U3VY93T\\",\\"valid\\":true,\\"order\\":7,\\"isVisible\\":true,\\"label\\":\\"RT\\"},{\\"points\\":[{\\"x\\":1040.2930422069282,\\"y\\":284.3978382144667,\\"id\\":\\"1zdkvfsO\\"},{\\"x\\":1229.7048069128111,\\"y\\":284.3978382144667,\\"id\\":\\"L7E6NIDx\\"},{\\"x\\":1213.234218677517,\\"y\\":383.22136762623165,\\"id\\":\\"maDtUPWR\\"},{\\"x\\":1023.822453971634,\\"y\\":403.80960292034933,\\"id\\":\\"xCuDp9g0\\"}],\\"id\\":\\"VvfLXlii\\",\\"valid\\":true,\\"order\\":8,\\"isVisible\\":true,\\"label\\":\\"lineTool\\"}]},\\"tagTool\\":{\\"toolName\\":\\"tagTool\\",\\"result\\":[{\\"sourceID\\":\\"\\",\\"id\\":\\"5939weRA\\",\\"result\\":{\\"class1\\":\\"option1\\",\\"class2\\":\\"aoption1\\"}}]},\\"textTool\\":{\\"toolName\\":\\"textTool\\",\\"result\\":[{\\"id\\":\\"OhdGIhFX\\",\\"sourceID\\":\\"\\",\\"value\\":{\\"描述的关键\\":\\"我的描述\\"}},{\\"id\\":\\"1TN5jPTb\\",\\"sourceID\\":\\"\\",\\"value\\":{\\"描述的关键1\\":\\"我的描述1\\"}}]}}","urls": {"42": "http://localhost:8000/api/v1/tasks/attachment/upload/6/1/d9c34a05-screen.png"},"fileNames": {"42": ""}}',
            "annotated_count": 4,
        }
    ]
    out_data_dir = Path(gettempdir())

    # run
    file_full_path = converter.convert(
        config={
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
                        "textConfigurable": True,
                        "textCheckType": 4,
                        "customFormat": "",
                        "attributeList": [{"key": "rectTool", "value": "rectTool"}],
                    },
                },
                {
                    "tool": "pointTool",
                    "config": {
                        "upperLimit": 10,
                        "isShowCursor": False,
                        "attributeConfigurable": True,
                        "copyBackwardResult": False,
                        "textConfigurable": True,
                        "textCheckType": 0,
                        "customFormat": "",
                        "attributeList": [{"key": "pointTool", "value": "pointTool"}],
                    },
                },
                {
                    "tool": "polygonTool",
                    "config": {
                        "isShowCursor": False,
                        "lineType": 0,
                        "lineColor": 0,
                        "drawOutsideTarget": False,
                        "edgeAdsorption": True,
                        "copyBackwardResult": False,
                        "attributeConfigurable": True,
                        "textConfigurable": True,
                        "textCheckType": 0,
                        "customFormat": "",
                        "attributeList": [
                            {"key": "polygonTool", "value": "polygonTool"}
                        ],
                        "lowerLimitPointNum": "4",
                        "upperLimitPointNum": 100,
                    },
                },
                {
                    "tool": "lineTool",
                    "config": {
                        "isShowCursor": False,
                        "lineType": 0,
                        "lineColor": 1,
                        "edgeAdsorption": True,
                        "outOfTarget": True,
                        "copyBackwardResult": False,
                        "attributeConfigurable": True,
                        "textConfigurable": True,
                        "textCheckType": 4,
                        "customFormat": "^[\\s\\S]{1,3}$",
                        "lowerLimitPointNum": 4,
                        "upperLimitPointNum": "",
                        "attributeList": [{"key": "lineTool", "value": "lineTool"}],
                    },
                },
                {"tool": "tagTool"},
                {"tool": "textTool"},
            ],
            "tagList": [
                {
                    "key": "类别1",
                    "value": "class1",
                    "isMulti": True,
                    "subSelected": [
                        {"key": "选项1", "value": "option1", "isDefault": True},
                        {"key": "选项2", "value": "option2", "isDefault": False},
                    ],
                },
                {
                    "key": "类别2",
                    "value": "class2",
                    "isMulti": True,
                    "subSelected": [
                        {"key": "a选项1", "value": "aoption1", "isDefault": True},
                        {"key": "a选项2", "value": "aoption2", "isDefault": False},
                    ],
                },
            ],
            "attributes": [{"key": "RT", "value": "RT"}],
            "textConfig": [
                {
                    "label": "我的描述",
                    "key": "描述的关键",
                    "required": True,
                    "default": "",
                    "maxLength": 200,
                },
                {
                    "label": "我的描述1",
                    "key": "描述的关键1",
                    "required": True,
                    "default": "",
                    "maxLength": 200,
                },
            ],
            "fileInfo": {
                "type": "img",
                "list": [
                    {"id": 1, "url": "/src/img/example/bear6.webp", "result": "[]"}
                ],
            },
            "commonAttributeConfigurable": True,
        },
        input_data=input_data,
        out_data_dir=out_data_dir,
        out_data_file_name_prefix="task",
        format="JSON",
    )

    # check
    assert file_full_path


def _make_tf_sample(sample_id: int, filename: str, result_str: str, state: str = "DONE"):
    return {
        "id": sample_id,
        "state": state,
        "data": json.dumps({"result": result_str}),
        "file": {
            "filename": filename,
            "path": f"/upload/1/{filename}",
            "url": f"/{filename}",
        },
    }


def test_convert_to_tf_record_keeps_sample_example_alignment():
    # regression test: SKIPPED / empty-result samples must not shift the
    # pairing between exported .tfrecord files and their annotations
    from zipfile import ZipFile

    from tfrecord import example_pb2

    from labelu.internal.common.config import settings

    for name in ("alpha.png", "bravo.png", "charlie.png", "delta.png"):
        image_path = Path(settings.MEDIA_ROOT) / "upload" / "1" / name
        image_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (20, 20), (255, 0, 0)).save(image_path)

    rect_result = {
        "width": 20,
        "height": 20,
        "valid": True,
        "rotate": 0,
        "rectTool": {
            "toolName": "rectTool",
            "result": [
                {"x": 1, "y": 2, "width": 10, "height": 5, "label": "cat", "order": 1}
            ],
        },
    }

    input_data = [
        _make_tf_sample(1, "alpha.png", json.dumps(rect_result)),
        _make_tf_sample(2, "bravo.png", "{}", state="SKIPPED"),
        _make_tf_sample(3, "charlie.png", json.dumps(rect_result)),
        # API-created samples may carry an empty result string
        _make_tf_sample(4, "delta.png", ""),
    ]

    file_full_path = converter.convert(
        config={
            "attributes": [],
            "tools": [
                {
                    "tool": "rectTool",
                    "config": {"attributes": [{"key": "cat", "value": "cat"}]},
                }
            ],
        },
        input_data=input_data,
        out_data_dir=Path(gettempdir()),
        out_data_file_name_prefix="task",
        format="TF_RECORD",
    )

    with ZipFile(file_full_path) as zipf:
        # skipped / empty samples produce no file at all
        assert sorted(zipf.namelist()) == ["alpha.tfrecord", "charlie.tfrecord"]
        for name, expected_filename in (
            ("alpha.tfrecord", "alpha.png"),
            ("charlie.tfrecord", "charlie.png"),
        ):
            example = example_pb2.Example()
            example.ParseFromString(zipf.read(name))
            filename_feature = (
                example.features.feature["image/filename"]
                .bytes_list.value[0]
                .decode("utf-8")
            )
            assert filename_feature == expected_filename


def test_tf_record_classes_do_not_leak_across_samples(tmp_path, monkeypatch):
    from zipfile import ZipFile

    from tfrecord import example_pb2

    from labelu.internal.common.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", tmp_path)

    for name in ("first.png", "second.png"):
        image_path = tmp_path / "upload" / "1" / name
        image_path.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (20, 20), (255, 0, 0)).save(image_path)

    first_result = {
        "width": 20,
        "height": 20,
        "valid": True,
        "rotate": 0,
        "rectTool": {
            "toolName": "rectTool",
            "result": [
                {"x": 1, "y": 2, "width": 10, "height": 5, "label": "cat", "order": 1}
            ],
        },
    }
    second_result = {
        "width": 20,
        "height": 20,
        "valid": True,
        "rotate": 0,
        "rectTool": {
            "toolName": "rectTool",
            "result": [
                {"x": 2, "y": 3, "width": 8, "height": 6, "label": "dog", "order": 1}
            ],
        },
    }

    input_data = [
        _make_tf_sample(1, "first.png", json.dumps(first_result)),
        _make_tf_sample(2, "second.png", json.dumps(second_result)),
    ]

    file_full_path = converter.convert(
        config={
            "attributes": [],
            "tools": [
                {
                    "tool": "rectTool",
                    "config": {
                        "attributes": [
                            {"key": "cat", "value": "cat"},
                            {"key": "dog", "value": "dog"},
                        ]
                    },
                }
            ],
        },
        input_data=input_data,
        out_data_dir=tmp_path / "out",
        out_data_file_name_prefix="task",
        format="TF_RECORD",
    )

    with ZipFile(file_full_path) as zipf:
        first_ex = example_pb2.Example()
        first_ex.ParseFromString(zipf.read("first.tfrecord"))
        second_ex = example_pb2.Example()
        second_ex.ParseFromString(zipf.read("second.tfrecord"))

        assert list(
            first_ex.features.feature["image/object/class/text"].bytes_list.value
        ) == [b"cat"]
        assert list(
            first_ex.features.feature["image/object/class/label"].int64_list.value
        ) == [1]

        assert list(
            second_ex.features.feature["image/object/class/text"].bytes_list.value
        ) == [b"dog"]
        assert list(
            second_ex.features.feature["image/object/class/label"].int64_list.value
        ) == [2]


def test_tf_record_line_tool_populates_classes_text_and_label(tmp_path, monkeypatch):
    from zipfile import ZipFile

    from tfrecord import example_pb2

    from labelu.internal.common.config import settings

    monkeypatch.setattr(settings, "MEDIA_ROOT", tmp_path)

    image_path = tmp_path / "upload" / "1" / "line.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (20, 10), (0, 255, 0)).save(image_path)

    line_result = {
        "width": 20,
        "height": 10,
        "valid": True,
        "rotate": 0,
        "lineTool": {
            "toolName": "lineTool",
            "result": [
                {
                    "label": "lane",
                    "points": [{"x": 2, "y": 5}, {"x": 10, "y": 5}],
                    "order": 1,
                }
            ],
        },
    }

    input_data = [_make_tf_sample(1, "line.png", json.dumps(line_result))]

    file_full_path = converter.convert(
        config={
            "attributes": [],
            "tools": [
                {
                    "tool": "lineTool",
                    "config": {"attributes": [{"key": "lane", "value": "lane"}]},
                }
            ],
        },
        input_data=input_data,
        out_data_dir=tmp_path / "out",
        out_data_file_name_prefix="task",
        format="TF_RECORD",
    )

    with ZipFile(file_full_path) as zipf:
        ex = example_pb2.Example()
        ex.ParseFromString(zipf.read("line.tfrecord"))

        assert list(
            ex.features.feature["image/object/class/text"].bytes_list.value
        ) == [b"lane"]
        assert list(
            ex.features.feature["image/object/class/label"].int64_list.value
        ) == [1]
        assert list(
            ex.features.feature["image/object/line/x"].float_list.value
        ) == pytest.approx([0.1, 0.5])
        assert list(
            ex.features.feature["image/object/line/y"].float_list.value
        ) == pytest.approx([0.5, 0.5])


def test_convert_to_coco_polygon_bbox_uses_top_left_origin(tmp_path):
    corners = [(100, 200), (300, 200), (300, 260), (100, 260)]
    triangle = [(10.5, 40.0), (50.5, 20.0), (30.0, 70.0)]
    result = {
        "width": 640,
        "height": 480,
        "rotate": 0,
        "polygonTool": {
            "toolName": "polygonTool",
            "result": [
                {
                    "label": "car",
                    "points": [{"x": x, "y": y} for x, y in corners],
                },
                {
                    "label": "car",
                    "points": [{"x": x, "y": y} for x, y in triangle],
                },
                {
                    "label": "car",
                    "points": [],
                },
            ],
        },
        "rectTool": {
            "toolName": "rectTool",
            "result": [
                {"label": "car", "x": 100, "y": 200, "width": 200, "height": 60}
            ],
        },
    }
    sample = {
        "id": 1,
        "state": "DONE",
        "file": {"filename": "a.jpg", "path": "a.jpg"},
        "data": json.dumps({"result": json.dumps(result)}),
    }

    out_path = converter.convert(
        config={"attributes": [{"key": "Car", "value": "car"}], "tools": []},
        input_data=[sample],
        out_data_dir=tmp_path,
        out_data_file_name_prefix="1",
        format="COCO",
    )

    coco = json.loads(Path(out_path).read_text(encoding="utf-8"))
    annotations = coco["annotations"]
    assert len(annotations) == 4
    # Rectangular polygon and rect covering the same region must yield identical COCO bbox
    assert annotations[0]["bbox"] == [100, 200, 200, 60]
    assert annotations[3]["bbox"] == [100, 200, 200, 60]
    assert annotations[0]["area"] == pytest.approx(12000.0)
    # Non-rectangular polygon with floating-point coordinates
    assert annotations[1]["bbox"] == pytest.approx([10.5, 20.0, 40.0, 50.0])
    # Empty polygon points should not raise ValueError
    assert annotations[2]["bbox"] == []
    assert annotations[2]["area"] == 0.0
