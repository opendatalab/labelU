# LabelU 文本标注模块接口文档

> 面向 Git 项目方 / 第三方调用方
> 适用范围：`media_type=TEXT` 的任务，包括文本分类、问答/回复、工具调用及多轮对话标注。
> 本文以当前文本标注实现为准；通用 OpenAPI 文档仍可访问服务的 `/docs`。

## 1. 服务约定

### 1.1 Base URL

```text
http://{host}:{port}/api/v1
```

本文示例使用：

```bash
BASE_URL="http://127.0.0.1:8000/api/v1"
TOKEN="Bearer <access_token>"
```

除登录外，下列接口都需要请求头：

```http
Authorization: Bearer <access_token>
Content-Type: application/json
```

文件上传使用 `multipart/form-data`，不要手动设置其 `Content-Type` 边界。调用方还必须是任务所有者或协作者。

### 1.2 登录获取 Token

```http
POST /users/login
```

```json
{
  "username": "user@example.com",
  "password": "your-password"
}
```

响应中的 `data.token` 已包含 `Bearer ` 前缀，可直接作为 `Authorization` 的值。

### 1.3 响应包装

普通响应：

```json
{
  "data": {}
}
```

列表响应：

```json
{
  "meta_data": {
    "total": 2,
    "page": 0,
    "size": 2
  },
  "data": []
}
```

业务错误：

```json
{
  "msg": "this dataset file has already been imported",
  "err_code": 51002
}
```

参数校验失败返回 HTTP 422，并额外包含 `errors` 数组。

### 1.4 两个双重 JSON 字段

对接时最容易出错的是以下两个字段，它们传输的是**字符串**，不是嵌套对象：

| 字段 | 内容 |
| --- | --- |
| `task.config` | 文本工具配置对象经 `JSON.stringify(...)` 后的字符串 |
| `sample.data.result` | 标注结果对象经 `JSON.stringify(...)` 后的字符串 |

前端/调用方保存时使用 `JSON.stringify`，读取后使用 `JSON.parse`。

## 2. 接口总览

| 功能 | 方法 | 路径 | 成功状态码 |
| --- | --- | --- | --- |
| 创建文本任务 | POST | `/tasks` | 201 |
| 配置文本工具 | PATCH | `/tasks/{task_id}` | 200 |
| 上传数据集/预标注附件 | POST | `/tasks/{task_id}/attachments` | 201 |
| 导入文本数据集 | POST | `/tasks/{task_id}/samples/import-text` | 201 |
| 导入独立预标注文件 | POST | `/tasks/{task_id}/pre_annotations` | 201 |
| 查询样本列表 | GET | `/tasks/{task_id}/samples` | 200 |
| 查询样本详情 | GET | `/tasks/{task_id}/samples/{sample_id}` | 200 |
| 保存标注/更新状态 | PATCH | `/tasks/{task_id}/samples/{sample_id}` | 200 |
| 创建导出任务 | POST | `/tasks/{task_id}/samples/export?export_type=JSONL` | 200 |
| 查询导出进度 | GET | `/tasks/{task_id}/samples/export/{job_id}` | 200 |
| 下载导出文件 | GET | `/tasks/{task_id}/samples/export/{job_id}/download` | 200 |
| 删除未再使用的附件 | DELETE | `/tasks/{task_id}/attachments` | 200 |

## 3. 创建并配置文本任务

### 3.1 创建任务

```http
POST /tasks
```

```json
{
  "name": "客服问答标注",
  "media_type": "TEXT",
  "description": "客服 Query 分类及回复标注",
  "tips": "请选择场景并填写标准回复"
}
```

响应示例：

```json
{
  "data": {
    "id": 9,
    "name": "客服问答标注",
    "media_type": "TEXT",
    "status": "DRAFT",
    "config": null
  }
}
```

### 3.2 更新文本工具配置

```http
PATCH /tasks/{task_id}
```

逻辑配置对象如下：

```json
{
  "text": {
    "tags": [
      {
        "key": "业务场景",
        "value": "scene",
        "multi": false,
        "options": [
          { "key": "售后", "value": "after", "color": "#10B981" },
          { "key": "支付", "value": "payment", "color": "#165DFF" }
        ]
      }
    ],
    "texts": [
      { "key": "标准回复", "value": "response" },
      { "key": "工具调用", "value": "tools" }
    ]
  }
}
```

实际 HTTP 请求必须将上述对象序列化为 `config` 字符串：

```json
{
  "media_type": "TEXT",
  "config": "{\"text\":{\"tags\":[{\"key\":\"业务场景\",\"value\":\"scene\",\"multi\":false,\"options\":[{\"key\":\"售后\",\"value\":\"after\",\"color\":\"#10B981\"},{\"key\":\"支付\",\"value\":\"payment\",\"color\":\"#165DFF\"}]}],\"texts\":[{\"key\":\"标准回复\",\"value\":\"response\"},{\"key\":\"工具调用\",\"value\":\"tools\"}]}}"
}
```

字段说明：

- `tags[]`：分类属性组，对应结果协议中的 `tagTool`。
- `tags[].key`：界面显示名；`tags[].value`：结果字段名，需保持稳定且同组内唯一。
- `tags[].multi`：是否允许多选；无论单选或多选，结果值均使用数组。
- `tags[].options[]`：可选值及颜色；`key` 为显示名，`value` 为导出的实际值。
- `texts[]`：文本属性，对应 `textTool`；`key` 为显示名，`value` 为结果字段名。
- 多轮对话建议使用 `turn1Query`、`turn1SoftGt`、`turn1Tools`、`turn2Query` 等字段名，便于按轮次分组。

## 4. 上传附件

```http
POST /tasks/{task_id}/attachments
Content-Type: multipart/form-data
```

表单字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `file` | File | 是 | 数据集或预标注文件 |

```bash
curl -X POST "$BASE_URL/tasks/9/attachments" \
  -H "Authorization: $TOKEN" \
  -F "file=@./dataset.jsonl"
```

响应示例：

```json
{
  "data": {
    "id": 58,
    "url": "/api/v1/tasks/attachment/upload/9/dataset.jsonl",
    "filename": "dataset.jsonl",
    "storage_backend": "local"
  }
}
```

保存返回的 `data.id`，后续作为 `attachment_id` 或 `file_id`。同一任务内同名附件不能重复上传；若后续导入失败且需要原文件名重试，可先删除该附件：

```http
DELETE /tasks/{task_id}/attachments
```

```json
{
  "attachment_ids": [58]
}
```

## 5. 导入文本数据集

```http
POST /tasks/{task_id}/samples/import-text
```

```json
{
  "attachment_id": 58
}
```

响应示例：

```json
{
  "data": {
    "imported": 2,
    "ids": [101, 102]
  }
}
```

约束与行为：

- 仅允许 `TEXT` 任务，否则返回 HTTP 400。
- 支持 `.txt`、`.jsonl`、`.json`、`.xlsx`，文本按 UTF-8/UTF-8-BOM 读取。
- 每条有效文本生成一个 `.txt` 附件及一个样本；返回 ID 是样本 ID，不是原始附件 ID。
- 同一个数据集附件只允许导入一次，重复导入返回 `err_code=51002`。
- 空行、空文本及无法识别的行会被跳过；整份文件没有有效文本时返回 HTTP 400。
- 行内带 `tags`、`texts`、`label` 或 `case_level` 时，会同时生成预标注，无需再次上传独立预标注文件。

### 5.1 TXT

每个非空行生成一个样本：

```text
怎么申请退款？
你们支持哪些支付方式？
```

### 5.2 JSONL（推荐）

每个非空行必须是一个独立 JSON 对象：

```jsonl
{"text":"怎么申请退款？","tags":{"scene":["after"]},"texts":{"response":"您好，可在订单详情页提交退款申请。"}}
{"query":"你们支持哪些支付方式？","label":"payment"}
```

字段规则：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `text` | string | 原始文本；优先于 `query` |
| `query` | string | 原始文本别名 |
| `tags` | object<string, string[]> | 各分类属性的预标注值 |
| `texts` | object<string, string> | 各文本属性的预标注值 |
| `label` / `case_level` | string | 兼容字段，写入默认分类属性 `label` |

JSONL 某一行不是合法 JSON 时会报 HTTP 400，错误消息包含行号。行内容为空对象、缺少 `text/query` 或文本为空时，该行被跳过。

### 5.3 JSON

支持单个对象或对象数组，对象字段与 JSONL 相同：

```json
[
  {
    "text": "怎么申请退款？",
    "tags": { "scene": ["after"] },
    "texts": { "response": "您好，可在订单详情页提交退款申请。" }
  }
]
```

### 5.4 XLSX

- 使用第一个工作表。
- 第一列为文本，第二列为可选标签。
- 如果首行任一单元格为 `text`、`query`、`label`、`content` 或 `sentence`（忽略大小写），首行按表头跳过。
- 第二列标签写入默认分类属性 `label`。

## 6. 独立预标注文件（可选）

如果数据导入时没有携带 `tags/texts`，可先上传 `.jsonl` 预标注文件，再调用：

```http
POST /tasks/{task_id}/pre_annotations
```

**请求体是数组**，不是单个对象：

```json
[
  {
    "file_id": 59
  }
]
```

JSONL 文件示例：

```jsonl
{"sample_name":"t00000058-000001.txt","annotations":{"tagTool":{"toolName":"tagTool","result":[{"id":"tag-1","type":"tag","value":{"scene":["after"]}}]},"textTool":{"toolName":"textTool","result":[{"id":"text-1","type":"text","value":{"response":"您好，可在订单详情页提交退款申请。"}}]}}}
```

- `sample_name` 必须与样本详情中的 `file.filename` 完全一致；兼容旧字段名 `file_name`。
- `annotations` 使用第 8 节的结果协议。
- 同一样本已有预标注时重复导入会返回 HTTP 400、`err_code=55003`。
- 预标注只在样本处于 `NEW` 状态时作为编辑器初始值；保存后应以 `sample.data.result` 为准。

## 7. 查询和保存样本

### 7.1 样本列表

```http
GET /tasks/{task_id}/samples?page=0&size=100&sort=inner_id:asc
```

`after`、`before`、`page` 必须且只能传一个。首页使用 `page=0`。`sort` 支持 `annotated_count`、`state`、`inner_id`、`updated_at`，方向为 `asc` 或 `desc`，也支持逗号分隔的多字段排序。

### 7.2 样本详情

```http
GET /tasks/{task_id}/samples/{sample_id}
```

响应示例（省略审计字段）：

```json
{
  "data": {
    "id": 101,
    "inner_id": 1,
    "state": "NEW",
    "annotated_count": 0,
    "is_pre_annotated": true,
    "data": {
      "result": "{}"
    },
    "file": {
      "id": 1001,
      "filename": "t00000058-000001.txt",
      "url": "/api/v1/tasks/attachment/upload/9/text/t00000058-000001.txt"
    }
  }
}
```

原始 Query 可通过 `file.url` 获取。`NEW` 表示未标注/暂存，`DONE` 表示已完成，`SKIPPED` 表示已跳过。

### 7.3 保存标注结果

```http
PATCH /tasks/{task_id}/samples/{sample_id}
```

JavaScript 示例：

```js
const annotations = {
  tagTool: {
    toolName: 'tagTool',
    result: [
      { id: 'tag-1', type: 'tag', value: { scene: ['after'] } },
    ],
  },
  textTool: {
    toolName: 'textTool',
    result: [
      {
        id: 'text-1',
        type: 'text',
        value: { response: '您好，可在订单详情页提交退款申请。' },
      },
    ],
  },
};

await fetch(`${BASE_URL}/tasks/9/samples/101`, {
  method: 'PATCH',
  headers: {
    Authorization: TOKEN,
    'Content-Type': 'application/json',
  },
  body: JSON.stringify({
    data: { result: JSON.stringify(annotations) },
    annotated_count: 2,
    state: 'DONE',
  }),
});
```

状态说明：

| `state` | 用途 | 数据行为 |
| --- | --- | --- |
| `DONE` | 审核通过/完成 | 保存 `data` 与 `annotated_count` |
| `NEW` | 暂存或驳回 | 保存 `data` 与 `annotated_count`，样本仍未完成 |
| `SKIPPED` | 跳过样本 | 只更新状态 |
| 省略/`null` | 兼容旧客户端 | 按 `DONE` 处理 |

驳回时，在结果对象根部增加 `_rejectReason` 字符串后再序列化：

```json
{
  "_rejectReason": "回复内容不完整",
  "tagTool": { "toolName": "tagTool", "result": [] },
  "textTool": { "toolName": "textTool", "result": [] }
}
```

## 8. 标注结果协议

`sample.data.result` 解析后的结构：

```json
{
  "tagTool": {
    "toolName": "tagTool",
    "result": [
      {
        "id": "tag-1",
        "type": "tag",
        "value": {
          "scene": ["after"]
        }
      }
    ]
  },
  "textTool": {
    "toolName": "textTool",
    "result": [
      {
        "id": "text-1",
        "type": "text",
        "value": {
          "response": "您好，可在订单详情页提交退款申请。",
          "tools": "[{\"name\":\"refund.create\",\"arguments\":{\"orderId\":\"A123\"}}]"
        }
      }
    ]
  },
  "_rejectReason": "可选：驳回原因"
}
```

- `id` 在单次结果中应唯一，可使用 UUID。
- `tagTool.result[].value` 的键来自任务 `text.tags[].value`，值始终为字符串数组。
- `textTool.result[].value` 的键来自任务 `text.texts[].value`，值为字符串。
- `tools` 本身也是文本字段；若表达工具调用，建议其内容使用 JSON 字符串，以便训练数据消费者再次解析。
- `_rejectReason` 为可选扩展字段，不属于具体工具。

## 9. 导出文本标注

文本任务推荐使用 `JSONL` 或 `XLSX`。

### 9.1 创建异步导出任务

```http
POST /tasks/{task_id}/samples/export?export_type=JSONL
```

```json
{
  "sample_ids": [101, 102]
}
```

`sample_ids` 应传非空样本 ID 数组。响应：

```json
{
  "data": {
    "id": 12,
    "task_id": 9,
    "export_type": "JSONL",
    "status": "PENDING",
    "sample_count": 2,
    "processed_count": 0,
    "skipped_count": null,
    "warning_message": null
  }
}
```

### 9.2 轮询导出状态

```http
GET /tasks/{task_id}/samples/export/{job_id}
```

状态依次为 `PENDING`、`PROCESSING`，最终为 `COMPLETED` 或 `FAILED`。只有 `COMPLETED` 才能下载。失败时读取 `error_message`。

### 9.3 下载

```http
GET /tasks/{task_id}/samples/export/{job_id}/download
```

本地存储直接返回文件；远程对象存储可能返回 HTTP 307 重定向，HTTP 客户端应允许跟随重定向并继续携带适当的认证策略。

JSONL 每行格式：

```jsonl
{"sample_name":"t00000058-000001.txt","text":"怎么申请退款？","tags":{"scene":["after"]},"texts":{"response":"您好，可在订单详情页提交退款申请。"},"reject_reason":"","state":"DONE"}
```

XLSX 固定前四列为：

```text
sample_name, text, state, reject_reason
```

后续列依次为分类属性和文本属性；同一单元格中的多个分类值使用 `|` 连接。

## 10. 常见错误

| HTTP | `err_code` | 常见原因 | 处理建议 |
| --- | --- | --- | --- |
| 401/403 | 40004 等 | Token 缺失、过期或不是当前用户 | 重新登录并检查 `Authorization` |
| 400 | 50000 | 非 TEXT 任务、文件格式错误、JSONL 行解析失败、没有有效文本 | 检查任务类型、文件扩展名及错误消息中的行号 |
| 400 | 51002 | 同名附件已存在或数据集已导入 | 更换文件名；失败重试时先清理孤立附件；不要重复导入同一数据集 |
| 400 | 55003 | 相同样本名已有预标注 | 避免“行内预标注”和“独立预标注”重复导入 |
| 404 | 50002 | 任务不存在 | 检查 `task_id` |
| 404 | 51001 | 附件不存在或存储文件缺失 | 检查上传响应中的附件 ID |
| 404 | 55001 | 样本不存在或不属于该任务 | 同时核对 `task_id`、`sample_id` |
| 422 | 30002 | 请求字段类型/格式错误 | 根据 `errors` 修正；注意两个双重 JSON 字段 |
| 422 | 55000 | 样本列表分页参数错误 | `after`、`before`、`page` 只传一个 |

## 11. 推荐对接顺序

1. 登录并保存完整 `data.token`。
2. `POST /tasks` 创建 `TEXT` 任务。
3. `PATCH /tasks/{task_id}` 写入字符串化的文本工具配置。
4. 上传数据集附件，取得附件 ID。
5. 调用 `/samples/import-text`，保存返回的样本 ID。
6. 若数据行没有预标注，再按需上传并导入独立预标注文件。
7. 查询样本，读取 `file.url` 获得原文，解析 `data.result` 获得已保存结果。
8. 用 `PATCH /samples/{sample_id}` 暂存（`NEW`）或完成（`DONE`）。
9. 创建 JSONL/XLSX 导出任务，轮询至 `COMPLETED` 后下载。
