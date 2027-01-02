import math
from typing import Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_core import PydanticCustomError


def _validate_finite(value: float, field_name: str) -> float:
    if isinstance(value, bool) or not math.isfinite(value):
        raise PydanticCustomError(
            "finite_number",
            "{field} must be a finite number",
            {"field": field_name},
        )
    return float(value)


def _clamp_epsilon(value: Union[float, None]) -> Union[float, None]:
    if value is None:
        return None
    fval = _validate_finite(value, "epsilon")
    return max(0.0, min(0.05, fval))


class InteractivePoint(BaseModel):
    x: float = Field(description="point x coordinate in image pixels")
    y: float = Field(description="point y coordinate in image pixels")
    label: Literal[0, 1] = Field(description="1 for foreground/positive click, 0 for background/negative click")

    @field_validator("x", "y")
    @classmethod
    def _finite_coord(cls, v: float, info) -> float:
        return _validate_finite(v, info.field_name)


class InteractiveBox(BaseModel):
    x1: float = Field(description="top-left x coordinate in image pixels")
    y1: float = Field(description="top-left y coordinate in image pixels")
    x2: float = Field(description="bottom-right x coordinate in image pixels")
    y2: float = Field(description="bottom-right y coordinate in image pixels")

    @field_validator("x1", "y1", "x2", "y2")
    @classmethod
    def _finite_coord(cls, v: float, info) -> float:
        return _validate_finite(v, info.field_name)


class InteractiveAutoLabelCommand(BaseModel):
    points: list[InteractivePoint] = Field(
        default_factory=list,
        description="foreground/background click prompts",
    )
    box: Union[InteractiveBox, None] = Field(
        default=None,
        description="optional bounding box prompt",
    )
    tool: Literal["polygonTool", "rectTool"] = Field(
        default="polygonTool",
        description="target annotation tool type",
    )
    label: Union[str, None] = Field(
        default=None,
        description="optional target label value",
    )
    epsilon: float = Field(
        default=0.005,
        description="Douglas-Peucker simplification factor clamped to [0.0, 0.05]",
    )

    @field_validator("epsilon")
    @classmethod
    def _validate_epsilon(cls, v: float) -> float:
        clamped = _clamp_epsilon(v)
        assert clamped is not None
        return clamped

    @model_validator(mode="after")
    def _require_prompt(self) -> "InteractiveAutoLabelCommand":
        if not self.points and self.box is None:
            raise PydanticCustomError(
                "missing_prompt",
                "At least one point or a bounding box must be provided",
            )
        return self


class AutoLabelCommand(BaseModel):
    overwrite: bool = Field(default=True, description="overwrite latest ai-generated pre-annotation")
    template_id: Union[int, None] = Field(default=None, description="reserved prompt template id")
    prompt: Union[str, None] = Field(default=None, description="optional prompt override")
    filter_by_labels: bool = Field(default=True, description="only keep results matching configured labels")
    box_threshold: Union[float, None] = Field(
        default=None, ge=0.0, le=1.0, description="optional detection box confidence threshold"
    )
    text_threshold: Union[float, None] = Field(
        default=None, ge=0.0, le=1.0, description="optional detection text confidence threshold"
    )
    epsilon: Union[float, None] = Field(
        default=None, description="optional polygon simplification epsilon clamped to [0.0, 0.05]"
    )

    @field_validator("epsilon")
    @classmethod
    def _validate_epsilon(cls, v: Union[float, None]) -> Union[float, None]:
        return _clamp_epsilon(v)


class BatchAutoLabelCommand(BaseModel):
    filter_by_labels: bool = Field(default=True, description="only keep results matching configured labels")
    sample_ids: Optional[list[int]] = Field(
        default=None, description="optional list of sample ids to process"
    )
    overwrite: bool = Field(
        default=False, description="re-run AI on already-annotated samples and overwrite existing AI pre-annotations"
    )
    prompt: Union[str, None] = Field(default=None, description="optional prompt override")
    box_threshold: Union[float, None] = Field(
        default=None, ge=0.0, le=1.0, description="optional detection box confidence threshold"
    )
    text_threshold: Union[float, None] = Field(
        default=None, ge=0.0, le=1.0, description="optional detection text confidence threshold"
    )
    epsilon: Union[float, None] = Field(
        default=None, description="optional polygon simplification epsilon clamped to [0.0, 0.05]"
    )

    @field_validator("epsilon")
    @classmethod
    def _validate_epsilon(cls, v: Union[float, None]) -> Union[float, None]:
        return _clamp_epsilon(v)
