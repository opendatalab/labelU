from datetime import datetime
from typing import Any, Union

from pydantic import BaseModel, Field


class AutoLabelResponse(BaseModel):
    status: str = Field(description="auto-label job status")
    task_id: int = Field(description="task id")
    sample_id: int = Field(description="sample id")
    media_type: str = Field(description="media type")
    provider: str = Field(description="ai provider")
    model: Union[str, None] = Field(default=None, description="model name")
    latency_ms: Union[int, None] = Field(default=None, description="model latency in milliseconds")
    pre_annotation_id: Union[int, None] = Field(default=None, description="created or reused pre-annotation id")
    warning_message: Union[str, None] = Field(default=None, description="non-blocking warning message")


class InteractiveAutoLabelResultItem(BaseModel):
    id: str = Field(description="generated annotation item id")
    toolName: str = Field(description="normalized annotation tool name")
    label: Union[str, None] = Field(default=None, description="target label value")
    result: dict[str, Any] = Field(description="normalized editable geometry payload")
    score: Union[float, None] = Field(default=None, description="model confidence score")


class InteractiveAutoLabelResponse(BaseModel):
    task_id: int = Field(description="task id")
    sample_id: int = Field(description="sample id")
    provider: str = Field(description="ai provider")
    model: Union[str, None] = Field(default=None, description="model name")
    latency_ms: Union[int, None] = Field(default=None, description="model latency in milliseconds")
    results: list[InteractiveAutoLabelResultItem] = Field(
        default_factory=list, description="normalized non-destructive interactive segmentation results"
    )
    warning_message: Union[str, None] = Field(default=None, description="non-blocking warning message")


class AutoLabelJobResponse(BaseModel):
    id: int
    task_id: int
    status: str
    sample_count: int
    processed_count: int
    success_count: int
    failed_count: int
    failed_sample_ids: list[int] = Field(default_factory=list)
    error_message: Union[str, None] = None
    created_at: Union[datetime, None] = None
